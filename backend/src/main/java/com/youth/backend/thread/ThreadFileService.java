package com.youth.backend.thread;

import com.youth.backend.common.ApiException;
import com.youth.backend.common.ErrorCode;
import com.youth.backend.thread.HwpxFiller.Filled;
import com.youth.backend.thread.HwpxFiller.Write;
import com.youth.backend.thread.ThreadDtos.FileField;
import com.youth.backend.thread.ThreadDtos.FileList;
import com.youth.backend.thread.ThreadDtos.FileRow;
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
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeSet;

/** 실무자: 저장된 값과 초안을 양식 파일에 채워 준다. 채운 파일은 저장하지 않고 받을 때마다 만든다 */
@Service
public class ThreadFileService {
    private static final Logger log = LoggerFactory.getLogger(ThreadFileService.class);

    private final DocThreadRepository threads;
    private final ThreadDocRepository docs;
    private final ThreadAnswerService answers;
    private final ThreadFormService forms;
    private final ThreadSpotService spots;
    private final TransactionTemplate tx;
    private final JsonMapper json;

    ThreadFileService(DocThreadRepository threads, ThreadDocRepository docs, ThreadAnswerService answers, ThreadFormService forms,
                      ThreadSpotService spots, TransactionTemplate tx, JsonMapper json) {
        this.threads = threads;
        this.docs = docs;
        this.answers = answers;
        this.forms = forms;
        this.spots = spots;
        this.tx = tx;
        this.json = json;
    }

    /** 한 번에 읽어 둔 것. fields는 고른 유형의 채울 칸(칸 번호 → 칸), values는 칸 번호 → 값, spots는 자리를 찾기 전이면 null */
    private record Input(String status, Path folder, List<String> names, Map<String, JsonNode> fields, Map<String, String> values, JsonNode spots) {
    }

    /** 채워 본 결과. 못 채웠으면 file이 null이고 message가 까닭이다. replaced는 안내 글을 지우고 쓴 칸 */
    private record Made(byte[] file, Set<String> filled, Set<String> replaced, String message) {
        static Made no(String why) {
            return new Made(null, Set.of(), Set.of(), why);
        }
    }

    record Download(String name, byte[] file) {
    }

    /** 파일마다 받을 수 있는지와, 못 채운 칸. 실제로 채워 보고 답해서 받은 파일과 다르지 않다 */
    FileList list(Long userId, Long threadId) {
        Input in = found(userId, threadId);
        Set<String> filled = new TreeSet<>();
        List<FileRow> rows = new ArrayList<>();
        for (int no = 1; no <= in.names.size(); no++) {
            Made made = make(in, no);
            filled.addAll(made.filled);
            rows.add(new FileRow(no, in.names.get(no - 1), made.file != null, made.message, made.filled.size(),
                    in.fields.keySet().stream().filter(made.replaced::contains).map(id -> in.fields.get(id).path("label").asString("")).toList()));
        }
        List<FileField> left = new ArrayList<>();
        in.fields.forEach((id, f) -> {
            if (!filled.contains(id)) left.add(new FileField(id, f.path("form").asString(""), f.path("label").asString(""),
                    in.values.containsKey(id) ? "NO_SPOT" : "NO_VALUE"));
        });
        return new FileList(in.status, rows, left, "DONE".equals(in.status) && in.spots == null && in.folder != null);
    }

    Download download(Long userId, Long threadId, int no) {
        Input in = found(userId, threadId);
        if (no < 1 || no > in.names.size()) throw new ApiException(ErrorCode.NOT_FOUND);
        if (!"DONE".equals(in.status)) throw new ApiException(ErrorCode.INVALID_INPUT, "내용을 확인하고 승인한 뒤에 받을 수 있어요.");
        Made made = make(in, no);
        if (made.file == null) throw new ApiException(ErrorCode.INVALID_INPUT, made.message);
        String name = in.names.get(no - 1).replaceFirst("\\.[^.]*$", "").replaceAll("[\\\\/:*?\"<>|\\p{Cntrl}]", "_");
        return new Download(name + "_작성.hwpx", made.file);
    }

    /** 승인했는데 자리가 아직 없으면 찾을 때까지 기다린다. 승인 전에는 AI를 부르지 않는다 */
    private Input found(Long userId, Long threadId) {
        Input in = read(userId, threadId);
        if (in.spots != null || !"DONE".equals(in.status)) return in;
        spots.ensure(userId, threadId);
        return read(userId, threadId);
    }

    private Input read(Long userId, Long threadId) {
        return tx.execute(s -> {
            DocThread thread = threads.findByThreadIdAndUserId(threadId, userId).orElseThrow(() -> new ApiException(ErrorCode.NOT_FOUND));
            ThreadDoc doc = latest(threadId, ThreadDoc.FORM);
            if (doc == null) throw new ApiException(ErrorCode.INVALID_INPUT, "양식을 먼저 올려 주세요.");
            JsonNode form = json.readTree(doc.getContent()), saved = answers.saved(threadId);
            if (saved == null) saved = json.createObjectNode();
            ThreadDoc spots = latest(threadId, ThreadDoc.SPOTS), draft = latest(threadId, ThreadDoc.DRAFT);

            List<String> names = new ArrayList<>();
            form.path("files").forEach(f -> names.add(f.asString("")));
            // 저장된 값만 쓴다. 프로필이나 다른 스레드의 값을 여기서 채우면 사용자가 확인하고 승인한 내용과 달라진다
            Map<String, String> common = new HashMap<>(), texts = new HashMap<>();
            saved.path("common").properties().forEach(e -> common.put(e.getKey(), e.getValue().asString("")));
            if (draft != null) json.readTree(draft.getContent()).path("sections")
                    .forEach(x -> texts.put(x.path("fieldId").asString(""), x.path("text").asString("")));

            Set<String> others = ThreadDraftService.otherForms(form, saved.path("applicantType").asString(""));
            Map<String, JsonNode> fields = new LinkedHashMap<>();
            Map<String, String> values = new HashMap<>();
            for (JsonNode f : form.path("fields")) {
                String id = f.path("fieldId").asString(""), by = f.path("fillBy").asString(""), shared = f.path("common").asString("");
                // 서명, 주민등록번호, 다른 사람의 칸은 채우지 않는다
                if (!Set.of("USER", "AI").contains(by) || others.contains(f.path("form").asString(""))) continue;
                fields.put(id, f);
                String value = by.equals("AI") ? texts.get(id) : shared.isEmpty() ? saved.path("values").path(id).asString("") : common.get(shared);
                if (value != null && !value.isBlank()) values.put(id, value);
            }
            return new Input(thread.getStatus(), forms.folder(doc.getFileUrl()), names, fields, values,
                    spots == null ? null : json.readTree(spots.getContent()).path("spots"));
        });
    }

    private ThreadDoc latest(Long threadId, String type) {
        return docs.findFirstByThreadIdAndDocTypeOrderByDocIdDesc(threadId, type).orElse(null);
    }

    private Made make(Input in, int no) {
        if (ThreadFormService.kind(in.names.get(no - 1)).equals("pdf")) return Made.no("PDF는 채워 드릴 수 없어요. 내용을 복사해서 옮겨 주세요.");
        if (in.folder == null || !Files.exists(in.folder.resolve(no + ".hwpx")) && !Files.exists(in.folder.resolve(no + ".hwp")))
            return Made.no("보관한 원본이 없어요. 양식을 다시 올려 주세요.");
        Path hwpx = HwpConverter.hwpx(in.folder, no);
        if (hwpx == null) return Made.no("이 HWP 파일은 채워 드릴 수 없어요. 내용을 복사해서 옮겨 주세요.");
        if (in.spots == null) return Made.no("DONE".equals(in.status) ? "채울 자리를 찾지 못했어요. 잠시 뒤 다시 시도해 주세요." : "승인하면 양식에서 채울 자리를 찾아요.");
        Map<Write, List<String>> writes = writes(in, no);
        if (writes.isEmpty()) return Made.no("이 파일에는 채울 수 있는 칸이 없어요.");
        try {
            Filled got = HwpxFiller.fill(hwpx, List.copyOf(writes.keySet()));
            if (got.done().isEmpty()) return Made.no("이 파일에는 채울 수 있는 칸이 없어요.");
            Set<String> filled = new TreeSet<>(), replaced = new TreeSet<>();
            got.done().forEach(w -> {
                filled.addAll(writes.get(w));
                if (w.was() != null) replaced.addAll(writes.get(w));
            });
            return new Made(got.file(), filled, replaced, null);
        } catch (IOException e) {
            log.warn("양식 채우기 실패: {}", e.getClass().getSimpleName());
            return Made.no("이 파일은 채워 드릴 수 없어요. 내용을 복사해서 옮겨 주세요.");
        }
    }

    /** 쓸 곳 → 칸 번호들. 성명처럼 한 칸이 여러 곳에 들어가기도 하고, 안내 글 한 자리에 서술 칸이 둘이기도 하다 */
    private static Map<Write, List<String>> writes(Input in, int no) {
        Map<Write, List<String>> out = new LinkedHashMap<>();
        Map<Write, Set<String>> guides = new LinkedHashMap<>();
        for (JsonNode s : in.spots) {
            if (s.path("file").asInt(0) != no) continue;
            String id = s.path("fieldId").asString(""), was = s.path("was").asString("");
            int section = s.path("section").asInt(-1), paragraph = s.path("paragraph").asInt(-1);
            if (!in.fields.containsKey(id)) continue; // 고르지 않은 유형의 칸이나 직접 작성할 칸이 같은 자리의 다른 칸을 막지 않게
            if (!was.isEmpty()) guides.computeIfAbsent(new Write(section, paragraph, null, null, "", was), k -> new LinkedHashSet<>()).add(id);
            else if (in.values.containsKey(id)) out.put(new Write(section, paragraph, number(s, "start"), number(s, "end"), in.values.get(id)), List.of(id));
        }
        guides.forEach((w, all) -> {
            List<String> ids = all.stream().filter(in.values::containsKey).toList();
            // 꼭 쓸 칸이 비었으면 그 안내까지 지우지 않는다. 해당자만 쓰거나 안 써도 되는 칸은 비어도 나머지를 쓴다
            if (ids.isEmpty() || all.stream().anyMatch(id -> !in.values.containsKey(id) && in.fields.get(id).path("when").asString("항상").equals("항상"))) return;
            String value = ids.size() == 1 ? in.values.get(ids.getFirst()) // 한 자리에 둘을 이어 쓰면 어느 글인지 알 수 있게 칸 이름을 붙인다
                    : String.join("\n\n", ids.stream().map(id -> "[" + in.fields.get(id).path("label").asString("") + "]\n" + in.values.get(id)).toList());
            out.put(new Write(w.section(), w.paragraph(), null, null, value, w.was()), ids);
        });
        return out;
    }

    private static Integer number(JsonNode spot, String name) {
        return spot.path(name).isInt() ? spot.path(name).asInt() : null;
    }
}
