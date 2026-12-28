package com.youth.backend.thread;

import com.youth.backend.common.ApiException;
import com.youth.backend.common.ErrorCode;
import com.youth.backend.thread.ThreadDtos.WriteResult;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ArrayNode;
import tools.jackson.databind.node.ObjectNode;

import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.Supplier;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** 실무자: 서술 칸의 질문과 초안. 개인 값은 이름만 Python에 보내고, 받은 글의 {월세} 같은 자리에 여기서 값을 넣는다 */
@Service
public class ThreadDraftService {
    // 답에 적혀 있으면 {성명}처럼 바꿔 보내는 것. 받은 글에서 다시 원래 값으로 돌아온다
    private static final List<String> HIDDEN = List.of("성명", "전화번호", "이메일", "주소");
    // 자리와 바로 뒤의 조사. "이고"의 "이"처럼 다른 말의 일부는 건드리지 않는다
    private static final Pattern SLOT = Pattern.compile("\\{([^{}]*)}(으로|로|(?:은|는|이|가|을|를|과|와)(?![가-힣]))?");

    private final DocThreadRepository threads;
    private final ThreadDocRepository docs;
    private final ThreadAnswerService answers;
    private final ThreadFormService forms;
    private final ThreadAiClient ai;
    private final TransactionTemplate tx;
    private final JsonMapper json;

    ThreadDraftService(DocThreadRepository threads, ThreadDocRepository docs, ThreadAnswerService answers, ThreadFormService forms,
                       ThreadAiClient ai, TransactionTemplate tx, JsonMapper json) {
        this.threads = threads;
        this.docs = docs;
        this.answers = answers;
        this.forms = forms;
        this.ai = ai;
        this.tx = tx;
        this.json = json;
    }

    /** 시작할 때 읽어 둔 것. fields는 고른 유형의 서술 칸(칸 번호 → 칸), slots는 저장된 값(이름 → 값) */
    private record Input(JsonNode form, ObjectNode answers, Map<String, JsonNode> fields, Map<String, String> slots) {
    }

    /** 초안 목록. 최근 것부터 */
    List<JsonNode> list(Long threadId) {
        return docs.findByThreadIdAndDocTypeOrderByDocIdDesc(threadId, ThreadDoc.DRAFT).stream().map(this::view).toList();
    }

    WriteResult questions(Long userId, Long threadId, OffsetDateTime updatedAt) {
        return alone(userId, threadId, () -> {
            Input in = tx.execute(s -> read(userId, threadId, updatedAt));
            var asked = asked(in);
            List<JsonNode> missing = in.fields.values().stream().filter(f -> !asked.contains(id(f))).toList();
            if (missing.isEmpty()) return new WriteResult(updatedAt, in.answers, null);
            add(in, ai.questions(body(in, missing)).path("questions"), false);
            return finish(userId, threadId, in, null);
        });
    }

    WriteResult write(Long userId, Long threadId, OffsetDateTime updatedAt) {
        return alone(userId, threadId, () -> {
            Input in = tx.execute(s -> read(userId, threadId, updatedAt));
            if (!asked(in).containsAll(in.fields.keySet())) throw new ApiException(ErrorCode.INVALID_INPUT, "질문을 먼저 만들어 주세요.");

            ObjectNode body = body(in, in.fields.values());
            boolean any = false;
            for (JsonNode q : in.answers.path("questions")) {
                if (!in.fields.containsKey(id(q))) continue; // 다른 유형의 칸
                String text = q.path("answer").asString("");
                any |= !text.isBlank();
                body.withArray("answers").addObject().put("fieldId", id(q)).put("question", q.path("question").asString(""))
                        .put("answer", hide(text, in.answers.path("common"))).put("more", q.path("more").asBoolean(false));
            }
            if (!any) throw new ApiException(ErrorCode.INVALID_INPUT, "질문에 하나 이상 답해 주세요.");
            body.put("asked", in.answers.path("asked").asBoolean(false));

            ObjectNode reply = ai.draft(body);
            if (!reply.path("questions").isEmpty()) {
                add(in, reply.path("questions"), true);
                return finish(userId, threadId, in, null);
            }
            in.answers.put("asked", true); // 다시 쓸 때는 더 묻지 않는다
            return finish(userId, threadId, in, draft(in, reply));
        });
    }

    /** 예전 글을 새 버전으로 복사한다. 지금 글도 남아서 다시 돌아올 수 있다 */
    WriteResult restore(Long userId, Long threadId, OffsetDateTime updatedAt, int version) {
        return alone(userId, threadId, () -> tx.execute(s -> {
            Input in = read(userId, threadId, updatedAt);
            ThreadDoc old = docs.findFirstByThreadIdAndDocTypeAndVersion(threadId, ThreadDoc.DRAFT, version)
                    .orElseThrow(() -> new ApiException(ErrorCode.NOT_FOUND));
            return finish(userId, threadId, in, (ObjectNode) json.readTree(old.getContent()));
        }));
    }

    /** 1분까지 걸리므로 @Transactional을 붙이지 않는다. 만드는 동안에는 같은 스레드의 저장과 양식 올리기를 막는다 */
    private WriteResult alone(Long userId, Long threadId, Supplier<WriteResult> work) {
        requireMine(userId, threadId);
        if (!forms.running.add(threadId)) throw new ApiException(ErrorCode.ALREADY_RUNNING);
        try {
            return work.get();
        } finally {
            forms.running.remove(threadId);
        }
    }

    private Input read(Long userId, Long threadId, OffsetDateTime updatedAt) {
        threads.lockUser(userId); // 저장하는 중이면 끝난 뒤에 읽는다
        if (!requireMine(userId, threadId).getUpdatedAt().toInstant().equals(updatedAt.toInstant()))
            throw new ApiException(ErrorCode.VERSION_CONFLICT);
        JsonNode form = docs.findFirstByThreadIdAndDocTypeOrderByDocIdDesc(threadId, ThreadDoc.FORM)
                .map(d -> json.readTree(d.getContent()))
                .orElseThrow(() -> new ApiException(ErrorCode.INVALID_INPUT, "양식을 먼저 올려 주세요."));
        ObjectNode saved = answers.saved(threadId) instanceof ObjectNode o ? o : json.createObjectNode();

        Set<String> others = otherForms(form, saved.path("applicantType").asString(""));
        Map<String, JsonNode> fields = new LinkedHashMap<>();
        for (JsonNode f : form.path("fields"))
            if ("AI".equals(f.path("fillBy").asString("")) && !others.contains(f.path("form").asString(""))) fields.put(id(f), f);
        if (fields.isEmpty()) throw new ApiException(ErrorCode.INVALID_INPUT, "이 양식에는 글을 써야 하는 칸이 없어요.");
        return new Input(form, saved, fields, slots(form, saved, others));
    }

    private WriteResult finish(Long userId, Long threadId, Input in, ObjectNode draft) {
        return tx.execute(s -> {
            threads.lockUser(userId);
            DocThread thread = requireMine(userId, threadId);
            answers.store(threadId, in.answers);
            JsonNode view = null;
            if (draft != null) {
                int version = docs.findFirstByThreadIdAndDocTypeOrderByDocIdDesc(threadId, ThreadDoc.DRAFT).map(ThreadDoc::getVersion).orElse(0) + 1;
                view = view(docs.save(new ThreadDoc(threadId, ThreadDoc.DRAFT, version, json.writeValueAsString(draft), null)));
            }
            thread.touch();
            return new WriteResult(thread.getUpdatedAt(), in.answers, view);
        });
    }

    private JsonNode view(ThreadDoc d) {
        return ((ObjectNode) json.readTree(d.getContent())).put("docId", d.getDocId()).put("version", d.getVersion())
                .put("createdAt", d.getCreatedAt().toString());
    }

    private DocThread requireMine(Long userId, Long threadId) {
        return threads.findByThreadIdAndUserId(threadId, userId).orElseThrow(() -> new ApiException(ErrorCode.NOT_FOUND));
    }

    private static String id(JsonNode n) {
        return n.path("fieldId").asString("");
    }

    /** 이미 질문이 있는 칸 */
    private static Set<String> asked(Input in) {
        Set<String> out = new HashSet<>();
        in.answers.path("questions").forEach(q -> out.add(id(q)));
        return out;
    }

    /** 새 질문은 늘 뒤에 붙인다. 화면이 답을 순서로 맞추기 때문이다. more는 초안 전에 한 번 더 묻는 질문 */
    private static void add(Input in, JsonNode questions, boolean more) {
        ArrayNode list = in.answers.withArray("questions");
        for (JsonNode q : questions) {
            if (!in.fields.containsKey(id(q))) continue;
            list.addObject().put("fieldId", id(q)).put("question", q.path("question").asString(""))
                    .put("example", q.path("example").asString("")).put("answer", "").put("more", more);
        }
        in.answers.put("asked", more);
    }

    /** 고른 유형이 내지 않는 서식의 이름. 유형을 고르지 않았으면 없다 */
    private static Set<String> otherForms(JsonNode form, String type) {
        Set<String> out = new HashSet<>();
        if (type.isEmpty()) return out;
        for (JsonNode f : form.path("forms")) {
            boolean mine = f.path("types").isEmpty();
            for (JsonNode t : f.path("types")) mine |= t.asString("").equals(type);
            if (!mine) out.add(f.path("name").asString(""));
        }
        return out;
    }

    /** 글에 넣을 수 있는 값. 이름이 같은데 값이 다르면 어느 것인지 알 수 없어서 뺀다 */
    private static Map<String, String> slots(JsonNode form, JsonNode saved, Set<String> others) {
        Map<String, String> out = new LinkedHashMap<>();
        saved.path("common").properties().forEach(e -> {
            if (!e.getValue().asString("").isBlank()) out.put(e.getKey(), e.getValue().asString());
        });
        Set<String> common = Set.copyOf(out.keySet()), unclear = new HashSet<>();
        for (JsonNode f : form.path("fields")) {
            String name = f.path("label").asString("").strip(), value = saved.path("values").path(id(f)).asString("");
            if (value.isBlank() || name.isEmpty() || common.contains(name) || others.contains(f.path("form").asString(""))) continue;
            String before = out.putIfAbsent(name, value);
            if (before != null && !before.equals(value)) unclear.add(name);
        }
        out.keySet().removeAll(unclear);
        return out;
    }

    private ObjectNode body(Input in, Iterable<JsonNode> fields) {
        ObjectNode body = json.createObjectNode();
        body.set("notice", in.form.path("notice"));
        body.set("criteria", in.form.path("criteria"));
        fields.forEach(body.putArray("fields")::add);
        in.slots.keySet().forEach(body.putArray("slots")::add);
        return body;
    }

    /** 번호는 Python도 가리지만 이름과 주소는 모양으로 알 수 없다. 저장된 값과 똑같은 글자를 찾아 가린다 */
    private static String hide(String text, JsonNode common) {
        for (String name : HIDDEN) {
            String value = common.path(name).asString("");
            if (value.length() > 1) text = text.replace(value, "{" + name + "}");
        }
        return text;
    }

    private ObjectNode draft(Input in, JsonNode reply) {
        ObjectNode out = json.createObjectNode();
        ArrayNode sections = out.putArray("sections"), review = out.putArray("review");
        for (JsonNode r : reply.path("review")) {
            ObjectNode item = review.addObject().put("fieldId", id(r)).put("criterion", r.path("criterion").asString(""))
                    .put("passed", r.path("passed").asBoolean(false));
            var details = item.putArray("details");
            r.path("details").forEach(d -> details.add(fill(d.asString(""), in.slots)));
        }
        for (JsonNode s : reply.path("sections")) {
            JsonNode field = in.fields.get(id(s));
            if (field == null) continue;
            String before = s.path("text").asString(""), text = fill(before, in.slots);
            sections.addObject().put("fieldId", id(s)).put("text", text);
            int max = field.path("maxLength").asInt(0), length = length(text);
            if (max > 0 && length > max && length(before) <= max) // 값을 넣어서 길어진 것은 Python이 모른다
                review.addObject().put("fieldId", id(s)).put("criterion", "글자 수").put("passed", false)
                        .putArray("details").add(max + "자를 넘음 (지금 " + length + "자)");
        }
        out.set("skippedFields", reply.path("skippedFields").isArray() ? reply.path("skippedFields") : json.createArrayNode());
        return out;
    }

    private static int length(String text) {
        return text.codePointCount(0, text.length());
    }

    /** {월세} 자리에 값을 넣고, 뒤의 조사를 값에 맞춘다. 값이 없는 자리는 확인 표시로 남긴다 */
    static String fill(String text, Map<String, String> values) {
        return SLOT.matcher(text).replaceAll(m -> {
            String name = m.group(1).strip(), value = values.get(name), after = m.group(2) == null ? "" : m.group(2);
            return Matcher.quoteReplacement(value == null
                    ? "[확인 필요: " + (name.isEmpty() ? "값" : name) + "]" + after
                    : value + (after.isEmpty() ? "" : josa(value, after)));
        });
    }

    /** 마지막 글자의 받침으로 고른다. 영어처럼 읽는 법을 모르면 AI가 쓴 조사를 그대로 둔다 */
    private static String josa(String value, String josa) {
        int i = value.length() - 1;
        while (i >= 0 && !Character.isLetterOrDigit(value.charAt(i))) i--; // 닫는 괄호 등은 건너뛴다
        if (i < 0) return josa;
        char c = value.charAt(i);
        int end; // 0 받침 없음, 8 ㄹ, 나머지는 다른 받침
        if (c >= '가' && c <= '힣') end = (c - '가') % 28;
        else if (c >= '0' && c <= '9') end = "178".indexOf(c) >= 0 ? 8 : "036".indexOf(c) >= 0 ? 1 : 0; // 일 칠 팔 / 영 삼 육
        else return josa;
        return switch (josa) {
            case "으로", "로" -> end == 0 || end == 8 ? "로" : "으로";
            case "은", "는" -> end == 0 ? "는" : "은";
            case "이", "가" -> end == 0 ? "가" : "이";
            case "을", "를" -> end == 0 ? "를" : "을";
            default -> end == 0 ? "와" : "과";
        };
    }
}
