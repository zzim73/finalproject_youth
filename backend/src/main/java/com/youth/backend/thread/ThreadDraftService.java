package com.youth.backend.thread;

import com.youth.backend.common.ApiException;
import com.youth.backend.common.ErrorCode;
import com.youth.backend.thread.ThreadDtos.WriteRequest;
import com.youth.backend.thread.ThreadDtos.WriteResult;
import jakarta.servlet.http.HttpServletResponse;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ArrayNode;
import tools.jackson.databind.node.ObjectNode;

import java.time.OffsetDateTime;
import java.util.Comparator;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.BiConsumer;
import java.util.function.Supplier;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** 실무자: 서술 칸의 질문과 초안. 개인 값은 이름만 Python에 보내고, 받은 글의 {월세} 같은 자리에 여기서 값을 넣는다 */
@Service
public class ThreadDraftService {
    private static final Logger log = LoggerFactory.getLogger(ThreadDraftService.class);
    // 답에 적혀 있으면 {성명}처럼 바꿔 보내는 것. 받은 글에서 다시 원래 값으로 돌아온다
    private static final List<String> HIDDEN = List.of("성명", "전화번호", "이메일", "주소");
    // 자리와 바로 뒤의 조사. "이고"의 "이"처럼 다른 말의 일부는 건드리지 않는다
    private static final Pattern SLOT = Pattern.compile("\\{([^{}]*)}(으로|로|(?:은|는|이|가|을|를|과|와)(?![가-힣]))?");

    private static final int MAX_SAID = 1000, RECENT = 10; // 채팅 한 번의 길이, AI에 함께 보내는 앞의 말

    private final DocThreadRepository threads;
    private final ThreadDocRepository docs;
    private final ThreadAnswerService answers;
    private final ThreadFormService forms;
    private final ThreadAiClient ai;
    private final ThreadSpotService spots;
    private final TransactionTemplate tx;
    private final JsonMapper json;

    ThreadDraftService(DocThreadRepository threads, ThreadDocRepository docs, ThreadAnswerService answers, ThreadFormService forms,
                       ThreadAiClient ai, ThreadSpotService spots, TransactionTemplate tx, JsonMapper json) {
        this.threads = threads;
        this.docs = docs;
        this.answers = answers;
        this.forms = forms;
        this.ai = ai;
        this.spots = spots;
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
            if (missing.isEmpty()) return new WriteResult(updatedAt, in.answers, null, null);
            add(in, ai.questions(body(in, missing)).path("questions"), false);
            return finish(userId, threadId, in, null);
        });
    }

    private record WritePrep(Input in, ObjectNode body) {
    }

    private record RevisePrep(Input in, ObjectNode now, ObjectNode chat, ArrayNode turns, ObjectNode body, String said, boolean edited) {
    }

    WriteResult write(Long userId, Long threadId, OffsetDateTime updatedAt) {
        return alone(userId, threadId, () -> {
            WritePrep p = prepareWrite(userId, threadId, updatedAt);
            return completeWrite(userId, threadId, p.in, ai.draft(p.body));
        });
    }

    private WritePrep prepareWrite(Long userId, Long threadId, OffsetDateTime updatedAt) {
        Input in = tx.execute(s -> read(userId, threadId, updatedAt));
        if (!asked(in).containsAll(in.fields.keySet())) throw new ApiException(ErrorCode.INVALID_INPUT, "질문을 먼저 만들어 주세요.");
        ObjectNode body = body(in, in.fields.values());
        if (!answers(in, body)) throw new ApiException(ErrorCode.INVALID_INPUT, "질문에 하나 이상 답해 주세요.");
        boolean asked = in.answers.path("asked").asBoolean(false);
        body.put("asked", asked);
        if (asked) spots.start(userId, threadId); // 이번에는 글을 쓴다. 기다리는 동안 양식에서 쓸 자리도 찾는다
        return new WritePrep(in, body);
    }

    private WriteResult completeWrite(Long userId, Long threadId, Input in, ObjectNode reply) {
        if (!reply.path("questions").isEmpty()) {
            add(in, reply.path("questions"), true);
            return finish(userId, threadId, in, null);
        }
        if (!in.answers.path("asked").asBoolean(false)) spots.start(userId, threadId); // 더 묻지 않고 바로 쓴 글이라 아직 찾지 않았다
        in.answers.put("asked", true); // 다시 쓸 때는 더 묻지 않는다
        return finish(userId, threadId, in, draft(in, reply));
    }

    /** 저장된 질문과 답을 담는다. 답이 하나라도 있으면 true */
    private static boolean answers(Input in, ObjectNode body) {
        boolean any = false;
        ArrayNode list = body.putArray("answers");
        for (JsonNode q : in.answers.path("questions")) {
            if (!in.fields.containsKey(id(q))) continue; // 다른 유형의 칸
            String text = q.path("answer").asString("");
            any |= !text.isBlank();
            list.addObject().put("fieldId", id(q)).put("question", q.path("question").asString(""))
                    .put("answer", hide(text, in.answers.path("common"))).put("more", q.path("more").asBoolean(false));
        }
        return any;
    }

    /** 주고받은 말. 없으면 null */
    JsonNode chat(Long threadId) {
        return docs.findFirstByThreadIdAndDocTypeOrderByDocIdDesc(threadId, ThreadDoc.CHAT).map(d -> json.readTree(d.getContent())).orElse(null);
    }

    /** 채팅으로 고치기. AI가 고친 칸만 바꾸고 나머지는 지금 글을 그대로 복사해 새 버전으로 만든다. 고친 칸이 없으면 말만 남긴다 */
    WriteResult revise(Long userId, Long threadId, WriteRequest request) {
        String said = checkInstruction(request.instruction());
        return alone(userId, threadId, () -> {
            RevisePrep p = prepareRevise(userId, threadId, request, said);
            return completeRevise(userId, threadId, p, ai.draft(p.body));
        });
    }

    /** 초안 쓰기·채팅 수정·이전 글 복원(SSE). 화면을 닫아도 끝까지 받아 DB에 저장한다 */
    void draftStream(Long userId, Long threadId, WriteRequest request, HttpServletResponse screen) {
        var sse = new ThreadSse.Writer(screen, json);
        try {
            if (request == null || request.updatedAt() == null)
                throw new ApiException(ErrorCode.INVALID_INPUT, "새로고침한 뒤 다시 시도해 주세요.");
            if (request.instruction() != null) {
                String said = checkInstruction(request.instruction());
                alone(userId, threadId, () -> {
                    RevisePrep p = prepareRevise(userId, threadId, request, said);
                    sse.start();
                    var buffer = new ThreadSse.SlotBuffer(p.in.slots);
                    ObjectNode got = ai.draftStream(p.body, relay(sse, buffer));
                    flushDelta(sse, buffer);
                    sse.send("step", Map.of("stage", "save", "message", "고친 글을 저장하고 있어요"));
                    sse.send("done", completeRevise(userId, threadId, p, got));
                    return null;
                });
            } else if (request.baseVersion() != null) {
                sse.send("done", restore(userId, threadId, request.updatedAt(), request.baseVersion()));
            } else {
                alone(userId, threadId, () -> {
                    WritePrep p = prepareWrite(userId, threadId, request.updatedAt());
                    sse.start();
                    var buffer = new ThreadSse.SlotBuffer(p.in.slots);
                    ObjectNode reply = ai.draftStream(p.body, relay(sse, buffer));
                    flushDelta(sse, buffer);
                    if (reply.path("questions").isEmpty()) sse.send("step", Map.of("stage", "save", "message", "초안을 저장하고 있어요"));
                    sse.send("done", completeWrite(userId, threadId, p.in, reply));
                    return null;
                });
            }
        } catch (ApiException e) {
            sse.error(e.code, e.getMessage());
        } catch (RuntimeException e) {
            log.error("초안 스트림 실패: {}", e.getClass().getSimpleName());
            sse.error(ErrorCode.INTERNAL_ERROR, ErrorCode.INTERNAL_ERROR.message);
        }
    }

    /** draft.delta의 {월세} 자리를 실제 값으로 채워 화면에 넘긴다. 단계가 바뀌면 보류 글자를 먼저 비운다 */
    private static BiConsumer<String, ObjectNode> relay(ThreadSse.Writer sse, ThreadSse.SlotBuffer buffer) {
        return (event, data) -> {
            if ("draft.delta".equals(event)) {
                for (var chunk : buffer.feed(data.path("fieldId").asString(""), data.path("pass").asInt(1), data.path("text").asString("")))
                    sse.send("draft.delta", Map.of("fieldId", chunk.fieldId(), "pass", chunk.pass(), "text", chunk.text()));
                return;
            }
            flushDelta(sse, buffer);
            sse.send(event, data);
        };
    }

    private static void flushDelta(ThreadSse.Writer sse, ThreadSse.SlotBuffer buffer) {
        var tail = buffer.flush();
        if (tail != null) sse.send("draft.delta", Map.of("fieldId", tail.fieldId(), "pass", tail.pass(), "text", tail.text()));
    }

    private static String checkInstruction(String instruction) {
        String said = instruction.strip();
        if (said.isEmpty()) throw new ApiException(ErrorCode.INVALID_INPUT, "어떻게 고칠지 적어 주세요.");
        ThreadAnswerService.check("채팅", said, MAX_SAID);
        return said;
    }

    private RevisePrep prepareRevise(Long userId, Long threadId, WriteRequest request, String said) {
        Input in = tx.execute(s -> read(userId, threadId, request.updatedAt()));
        ObjectNode now = docs.findFirstByThreadIdAndDocTypeOrderByDocIdDesc(threadId, ThreadDoc.DRAFT).map(d -> (ObjectNode) json.readTree(d.getContent()))
                .orElseThrow(() -> new ApiException(ErrorCode.INVALID_INPUT, "초안을 먼저 만들어 주세요."));
        ObjectNode chat = chat(threadId) instanceof ObjectNode o ? o : json.createObjectNode();
        ArrayNode turns = chat.withArray("turns");

        ObjectNode body = body(in, in.fields.values());
        answers(in, body);
        body.put("asked", true).put("instruction", hide(said, in.slots));
        boolean edited = false;
        ArrayNode sections = body.putArray("sections"), before = body.putArray("turns");
        for (JsonNode s : now.path("sections")) {
            if (!in.fields.containsKey(id(s))) continue;
            edited |= s.path("edited").asBoolean(false);
            // AI가 쓴 글은 값을 넣기 전의 글을 보낸다. 직접 고친 글과 예전 초안에는 그것이 없어서 저장된 값을 찾아 가린다
            sections.addObject().put("fieldId", id(s)).put("text", s.has("raw") ? s.path("raw").asString("") : hide(s.path("text").asString(""), in.slots));
        }
        if (sections.isEmpty()) throw new ApiException(ErrorCode.INVALID_INPUT, "초안을 먼저 만들어 주세요.");
        // 새로 적은 이름과 주소는 저장된 값이 아니라서 찾지 못한다
        boolean agreed = chat.path("agreed").asBoolean(false) || Boolean.TRUE.equals(request.agreed());
        if (edited && !agreed) throw new ApiException(ErrorCode.INVALID_INPUT, "직접 고친 글을 AI에 보내도 되는지 먼저 확인해 주세요.");
        for (int i = Math.max(0, turns.size() - RECENT); i < turns.size(); i++)
            before.addObject().put("who", "me".equals(turns.get(i).path("who").asString("")) ? "신청자" : "도우미")
                    .put("text", hide(turns.get(i).path("text").asString(""), in.slots));
        return new RevisePrep(in, now, chat, turns, body, said, edited);
    }

    private WriteResult completeRevise(Long userId, Long threadId, RevisePrep p, ObjectNode got) {
        String reply = fill(got.path("reply").asString(""), p.in.slots);
        ObjectNode draft = merge(p.now, draft(p.in, got));
        if (p.edited) p.chat.put("agreed", true);
        p.turns.addObject().put("who", "me").put("text", p.said);
        ObjectNode turn = p.turns.addObject().put("who", "ai").put("text", reply);
        return tx.execute(s -> {
            WriteResult done = finish(userId, threadId, p.in, draft);
            if (draft != null) {
                turn.put("version", done.draft().path("version").asInt());
                turn.set("fields", draft.path("changed"));
            }
            String content = json.writeValueAsString(p.chat);
            docs.findFirstByThreadIdAndDocTypeOrderByDocIdDesc(threadId, ThreadDoc.CHAT).ifPresentOrElse(
                    d -> d.rewrite(content), () -> docs.save(new ThreadDoc(threadId, ThreadDoc.CHAT, 1, content, null)));
            return new WriteResult(done.updatedAt(), done.answers(), done.draft(), reply);
        });
    }

    /** 지금 글에 고친 칸만 바꿔 넣는다. changed는 화면에서 어디가 바뀌었는지 보여 줄 칸 번호. 바뀐 칸이 없으면 null */
    private ObjectNode merge(ObjectNode now, ObjectNode got) {
        Map<String, JsonNode> fresh = new LinkedHashMap<>();
        got.path("sections").forEach(s -> fresh.put(id(s), s));
        ObjectNode out = now.deepCopy();
        ArrayNode sections = out.putArray("sections"), review = out.putArray("review"), changed = out.putArray("changed");
        for (JsonNode s : now.path("sections")) {
            JsonNode next = fresh.get(id(s));
            boolean same = next == null || next.path("text").asString("").equals(s.path("text").asString(""));
            sections.add(same ? s : next);
            if (!same) changed.add(id(s));
        }
        if (changed.isEmpty()) return null;
        Set<String> ids = new HashSet<>();
        changed.forEach(c -> ids.add(c.asString("")));
        now.path("review").forEach(r -> { if (!ids.contains(id(r))) review.add(r); });
        got.path("review").forEach(r -> { if (ids.contains(id(r))) review.add(r); });
        return out;
    }

    /** 예전 글을 새 버전으로 복사한다. 지금 글도 남아서 다시 돌아올 수 있다 */
    WriteResult restore(Long userId, Long threadId, OffsetDateTime updatedAt, int version) {
        return alone(userId, threadId, () -> tx.execute(s -> {
            Input in = read(userId, threadId, updatedAt);
            ThreadDoc old = docs.findFirstByThreadIdAndDocTypeAndVersion(threadId, ThreadDoc.DRAFT, version)
                    .orElseThrow(() -> new ApiException(ErrorCode.NOT_FOUND));
            ObjectNode draft = (ObjectNode) json.readTree(old.getContent());
            draft.remove("changed"); // 그때 고친 칸이지 이번에 고친 칸이 아니다
            return finish(userId, threadId, in, draft);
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
            return new WriteResult(thread.getUpdatedAt(), in.answers, view, null);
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
    static Set<String> otherForms(JsonNode form, String type) {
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

    /** 저장된 값이 적힌 곳을 {월세}처럼 바꾼다. 바꾼 자리를 다시 바꾸지 않게 한 번에, 긴 값부터 찾는다 */
    static String hide(String text, Map<String, String> slots) {
        Map<String, String> names = new LinkedHashMap<>();
        slots.entrySet().stream().filter(e -> e.getValue().strip().length() > 1)
                .sorted(Comparator.comparingInt(e -> -e.getValue().length())).forEach(e -> names.putIfAbsent(e.getValue(), e.getKey()));
        if (names.isEmpty()) return text;
        String any = String.join("|", names.entrySet().stream().map(e -> whole(e.getKey(), e.getValue())).toList());
        return Pattern.compile("\\{[^{}]*}|" + any).matcher(text)
                .replaceAll(m -> Matcher.quoteReplacement(names.containsKey(m.group()) ? "{" + names.get(m.group()) + "}" : m.group()));
    }

    /** 값을 찾는 규칙. 숫자로 시작하거나 끝나는 값은 "300자"의 30처럼 더 큰 수의 일부이거나 글 길이를 말하는 수면 건너뛴다 */
    private static String whole(String value, String name) {
        String find = Pattern.quote(value);
        if (HIDDEN.contains(name)) return find; // 주소의 번지처럼 일부만 겹쳐도 가리는 편이 안전하다
        if (Character.isDigit(value.charAt(0))) find = "(?<!\\d)(?<!\\d[.,])" + find;
        if (Character.isDigit(value.charAt(value.length() - 1))) find += "(?![.,]?\\d)(?!\\s*(?:글자|자(?![격료녀리택기])|줄|문장|문단))";
        return find;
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
            ObjectNode section = sections.addObject().put("fieldId", id(s)).put("text", text);
            section.put("raw", before); // 채팅으로 고칠 때 값 대신 이것을 보낸다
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
