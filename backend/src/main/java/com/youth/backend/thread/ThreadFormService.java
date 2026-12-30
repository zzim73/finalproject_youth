package com.youth.backend.thread;

import com.youth.backend.common.ApiException;
import com.youth.backend.common.ErrorCode;
import com.youth.backend.thread.ThreadAiClient.Upload;
import jakarta.servlet.http.HttpServletResponse;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.web.multipart.MultipartFile;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ObjectNode;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;

/** 실무자: 올린 양식 확인 → 원본 보관 → Python에 읽기 부탁 → 결과 저장 */
@Service
public class ThreadFormService {
    private static final Logger log = LoggerFactory.getLogger(ThreadFormService.class);
    private static final int MAX_FILES = 10;
    private static final Set<String> KINDS = Set.of("hwp", "hwpx", "pdf");

    private final DocThreadRepository threads;
    private final ThreadDocRepository docs;
    private final ThreadAiClient ai;
    private final TransactionTemplate tx;
    private final JsonMapper json;
    private final Path folder;
    // shortcut: 지금 양식을 읽거나 글을 쓰고 있는 스레드. 서버가 한 대일 때만 맞고, 여러 대로 늘리면 DB에 표시한다
    final Set<Long> running = ConcurrentHashMap.newKeySet();

    ThreadFormService(DocThreadRepository threads, ThreadDocRepository docs, ThreadAiClient ai, TransactionTemplate tx,
                      JsonMapper json, @Value("${thread.forms-dir:../data/thread-forms}") String folder) {
        this.threads = threads;
        this.docs = docs;
        this.ai = ai;
        this.tx = tx;
        this.json = json;
        this.folder = Path.of(folder); // Path로 바로 받으면 Spring이 ../ 를 웹 경로로 읽어 서버가 안 켜진다
    }

    /** 1분쯤 걸리므로 @Transactional을 붙이지 않는다. 붙이면 AI를 기다리는 동안 DB 연결을 계속 잡고 있다 */
    JsonNode upload(Long userId, Long threadId, List<MultipartFile> files) {
        requireMine(userId, threadId);
        List<Upload> uploads = check(files);
        if (!running.add(threadId)) throw new ApiException(ErrorCode.ALREADY_RUNNING);
        try {
            String saved = keep(threadId, uploads);
            convert(saved, uploads);
            ObjectNode form = ai.parseForms(uploads);
            var names = form.putArray("files");
            uploads.forEach(f -> names.add(f.name()));
            tx.executeWithoutResult(s -> replace(userId, threadId, json.writeValueAsString(form), saved));
            return form;
        } finally {
            running.remove(threadId);
        }
    }

    /** 양식 읽기(SSE). 진행 단계를 흘려보내고, 화면을 닫아도 끝까지 읽어 DB에 저장한다 */
    void uploadStream(Long userId, Long threadId, List<MultipartFile> files, HttpServletResponse screen) {
        var sse = new ThreadSse.Writer(screen, json);
        try {
            requireMine(userId, threadId);
            List<Upload> uploads = check(files);
            if (!running.add(threadId)) throw new ApiException(ErrorCode.ALREADY_RUNNING);
            try {
                String saved = keep(threadId, uploads);
                sse.start();
                if (uploads.stream().anyMatch(f -> kind(f.name()).equals("hwp"))) { // 오래 걸릴 수 있어 원본만 두고 먼저 알린다
                    sse.send("step", Map.of("stage", "convert", "message", "한글 양식을 준비하고 있어요"));
                    convert(saved, uploads);
                }
                ObjectNode form = ai.parseFormsStream(uploads, sse::send);
                sse.send("step", Map.of("stage", "save", "message", "결과를 저장하고 있어요"));
                var names = form.putArray("files");
                uploads.forEach(f -> names.add(f.name()));
                tx.executeWithoutResult(s -> replace(userId, threadId, json.writeValueAsString(form), saved));
                sse.send("done", form);
            } finally {
                running.remove(threadId);
            }
        } catch (ApiException e) {
            sse.error(e.code, e.getMessage());
        } catch (RuntimeException e) {
            log.error("양식 읽기 스트림 실패: {}", e.getClass().getSimpleName());
            sse.error(ErrorCode.INTERNAL_ERROR, ErrorCode.INTERNAL_ERROR.message);
        }
    }

    /** 새 양식은 칸 번호가 새로 매겨지므로, 예전 양식과 거기에 적은 답, 초안, 써넣을 자리를 함께 비운다 */
    private void replace(Long userId, Long threadId, String form, String saved) {
        threads.lockUser(userId); // 답을 저장하는 중이면 끝난 뒤에 바꾼다
        DocThread thread = requireMine(userId, threadId);
        docs.deleteTypes(threadId, List.of(ThreadDoc.FORM, ThreadDoc.ANSWERS, ThreadDoc.DRAFT, ThreadDoc.CHAT, ThreadDoc.SPOTS));
        docs.save(new ThreadDoc(threadId, ThreadDoc.FORM, 1, form, saved));
        thread.touch();
        threads.save(thread);
    }

    private DocThread requireMine(Long userId, Long threadId) {
        return threads.findByThreadIdAndUserId(threadId, userId).orElseThrow(() -> new ApiException(ErrorCode.NOT_FOUND));
    }

    private static List<Upload> check(List<MultipartFile> files) {
        if (files == null || files.isEmpty()) throw new ApiException(ErrorCode.INVALID_INPUT, "양식 파일을 골라 주세요.");
        if (files.size() > MAX_FILES) throw new ApiException(ErrorCode.INVALID_INPUT, "파일은 " + MAX_FILES + "개까지 올릴 수 있어요.");
        List<Upload> out = new ArrayList<>();
        for (MultipartFile f : files) {
            String name = f.getOriginalFilename() == null ? "" : f.getOriginalFilename();
            if (!KINDS.contains(kind(name))) throw new ApiException(ErrorCode.UNSUPPORTED_FILE, "HWP, HWPX, PDF 파일만 올릴 수 있어요.");
            if (f.isEmpty()) throw new ApiException(ErrorCode.INVALID_INPUT, "빈 파일이 있어요. 파일을 확인해 주세요.");
            try {
                out.add(new Upload(name, f.getBytes()));
            } catch (IOException e) {
                throw new ApiException(ErrorCode.INVALID_INPUT, "파일을 받지 못했어요. 다시 올려 주세요.");
            }
        }
        return out;
    }

    /** 원본을 둔 폴더. 보관하지 않은 예전 양식이면 null */
    Path folder(String saved) {
        return saved == null ? null : folder.resolve(saved);
    }

    static String kind(String name) {
        int dot = name.lastIndexOf('.');
        return dot < 0 ? "" : name.substring(dot + 1).toLowerCase(Locale.ROOT);
    }

    /** 원본을 git에서 제외된 폴더에 둔다. 올린 이름을 경로로 쓰면 다른 폴더에 저장될 수 있어 1.hwp처럼 새로 짓는다 */
    private String keep(Long threadId, List<Upload> files) {
        String place = threadId + "/" + UUID.randomUUID();
        try {
            Path to = Files.createDirectories(folder.resolve(place));
            for (int i = 0; i < files.size(); i++) {
                Files.write(to.resolve((i + 1) + "." + kind(files.get(i).name())), files.get(i).data());
            }
            return place;
        } catch (IOException e) {
            log.error("양식 원본 보관 실패: {}", e.getClass().getSimpleName());
            throw new ApiException(ErrorCode.INTERNAL_ERROR);
        }
    }

    /** HWP는 채워서 줄 수 있게 HWPX도 만들어 둔다. 못 바꿔도 양식은 읽는다 */
    private void convert(String saved, List<Upload> files) {
        for (int no = 1; no <= files.size(); no++) HwpConverter.hwpx(folder(saved), no);
    }
}
