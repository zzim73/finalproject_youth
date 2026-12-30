package com.youth.backend.thread;

import com.youth.backend.common.ApiException;
import com.youth.backend.thread.ThreadAiClient.Upload;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ConcurrentHashMap;

/**
 * 실무자: 양식 파일에서 칸마다 쓸 자리를 찾아 SPOTS로 저장한다. 양식마다 한 번만 AI를 부른다.
 * 초안을 쓰는 동안 뒤에서 찾고, 그때 못 찾았으면 승인할 때나 받을 때 다시 찾는다. 실패해도 초안과 승인에는 영향이 없다
 */
@Service
class ThreadSpotService {
    private static final Logger log = LoggerFactory.getLogger(ThreadSpotService.class);

    private final DocThreadRepository threads;
    private final ThreadDocRepository docs;
    private final ThreadFormService forms;
    private final ThreadAiClient ai;
    private final TransactionTemplate tx;
    private final JsonMapper json;
    // shortcut: 지금 찾고 있는 양식(FORM의 docId). 서버가 여러 대면 같은 양식을 두 번 찾을 수 있지만 하나만 저장된다
    private final Map<Long, CompletableFuture<Void>> running = new ConcurrentHashMap<>();

    ThreadSpotService(DocThreadRepository threads, ThreadDocRepository docs, ThreadFormService forms, ThreadAiClient ai,
                      TransactionTemplate tx, JsonMapper json) {
        this.threads = threads;
        this.docs = docs;
        this.forms = forms;
        this.ai = ai;
        this.tx = tx;
        this.json = json;
    }

    private record Input(Long userId, Long threadId, Long formId, Path folder, List<String> names, String fields) {
    }

    /** 뒤에서 찾기 시작한다. 기다리지 않는다. 내 스레드인지 확인한 뒤에 부른다 */
    void start(Long userId, Long threadId) {
        try {
            begin(userId, threadId);
        } catch (RuntimeException e) {
            log.warn("자리 찾기를 시작하지 못함: {}", e.getClass().getSimpleName());
        }
    }

    /** 아직 없으면 찾을 때까지 기다린다 */
    void ensure(Long userId, Long threadId) {
        begin(userId, threadId).join();
    }

    private CompletableFuture<Void> begin(Long userId, Long threadId) {
        Input in = read(userId, threadId);
        if (in == null) return CompletableFuture.completedFuture(null);
        var job = running.computeIfAbsent(in.formId, id -> CompletableFuture.runAsync(() -> find(in), r -> Thread.ofVirtual().name("spots").start(r)));
        job.whenComplete((ok, e) -> running.remove(in.formId, job));
        return job;
    }

    /** 찾을 것이 없으면 null: 이미 찾았거나, 보관한 원본이 없는 예전 양식 */
    private Input read(Long userId, Long threadId) {
        return tx.execute(s -> {
            ThreadDoc form = latest(threadId, ThreadDoc.FORM);
            if (form == null || form.getFileUrl() == null || latest(threadId, ThreadDoc.SPOTS) != null) return null;
            JsonNode content = json.readTree(form.getContent());
            List<String> names = new ArrayList<>();
            content.path("files").forEach(f -> names.add(f.asString("")));
            return new Input(userId, threadId, form.getDocId(), forms.folder(form.getFileUrl()), names, json.writeValueAsString(content.path("fields")));
        });
    }

    private void find(Input in) {
        try {
            List<Upload> files = files(in);
            // PDF만 올렸으면 찾을 것이 없다. 빈 목록을 저장해 다시 찾지 않는다. 칸 목록은 빈 양식에서 읽은 것이고 적은 값은 보내지 않는다
            JsonNode spots = files.isEmpty() ? json.createArrayNode() : ai.spots(files, in.fields).path("spots");
            tx.executeWithoutResult(s -> save(in, json.writeValueAsString(json.createObjectNode().set("spots", spots))));
        } catch (ApiException e) { // 까닭은 ThreadAiClient가 남겼다
            log.warn("자리를 찾지 못함: {}", e.code);
        } catch (IOException | RuntimeException e) {
            log.warn("자리를 찾지 못함: {}", e.getClass().getSimpleName());
        }
    }

    /** 채울 수 있는 파일만, 올린 순서를 이름으로 붙여서. 올린 이름에는 사람 이름이 있을 수 있다 */
    private static List<Upload> files(Input in) throws IOException {
        List<Upload> out = new ArrayList<>();
        for (int no = 1; no <= in.names.size(); no++) {
            Path hwpx = HwpConverter.hwpx(in.folder, no);
            if (hwpx != null) out.add(new Upload(no + ".hwpx", Files.readAllBytes(hwpx)));
            else if (HwpConverter.pending(in.folder, no)) throw new IOException("변환을 기다리는 HWP"); // 이 파일이 빠진 채 저장하면 다시 찾지 않는다
        }
        return out;
    }

    /** 찾는 사이에 양식을 다시 올렸으면 버린다. 칸 번호가 새로 매겨져 엉뚱한 칸에 쓰게 된다 */
    private void save(Input in, String content) {
        threads.lockUser(in.userId);
        ThreadDoc form = latest(in.threadId, ThreadDoc.FORM);
        if (form == null || !form.getDocId().equals(in.formId) || latest(in.threadId, ThreadDoc.SPOTS) != null) return;
        docs.save(new ThreadDoc(in.threadId, ThreadDoc.SPOTS, 1, content, null));
    }

    private ThreadDoc latest(Long threadId, String type) {
        return docs.findFirstByThreadIdAndDocTypeOrderByDocIdDesc(threadId, type).orElse(null);
    }
}
