package com.youth.backend.thread;

import com.youth.backend.common.ApiException;
import com.youth.backend.common.ErrorCode;
import com.youth.backend.profile.ProfileService;
import com.youth.backend.thread.ThreadDtos.AnswersRequest;
import com.youth.backend.thread.ThreadDtos.AnswersSaved;
import com.youth.backend.thread.ThreadDtos.Confirmed;
import com.youth.backend.user.User;
import com.youth.backend.user.UserRepository;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ObjectNode;

import java.time.OffsetDateTime;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Pattern;

/** 실무자: 신청 유형과 적은 값 임시저장, 프로필에 있는 값 꺼내 주기 */
@Service
public class ThreadAnswerService {
    private static final int MAX_LENGTH = 500, MAX_REPLY = 2000, MAX_TEXT = 10_000;
    // Python의 llm.py와 같은 규칙: 생년월일 6자리 + 성별 숫자로 시작하는 7자리
    private static final Pattern RRN = Pattern.compile(
            "(?<!\\d)\\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\\d|3[01])\\s*[-–]?\\s*[1-8]\\d{6}(?!\\d)");
    private static final Pattern ACCOUNT = Pattern.compile("(?:계좌|통장|은행|뱅크)[^\\d]{0,10}"
            + "(?!(?:19|20)\\d{2}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\\d|3[01])(?!-?\\d))\\d[\\d-]{8,18}\\d"); // 2026-12-26 같은 날짜는 뺀다

    private static final List<String> COMMON = List.of("성명", "생년월일", "성별", "전화번호", "이메일", "주소");

    private final DocThreadRepository threads;
    private final ThreadDocRepository docs;
    private final ProfileService profiles;
    private final UserRepository users;
    private final ThreadFormService forms;
    private final JsonMapper json;

    ThreadAnswerService(DocThreadRepository threads, ThreadDocRepository docs, ProfileService profiles, UserRepository users,
                        ThreadFormService forms, JsonMapper json) {
        this.threads = threads;
        this.docs = docs;
        this.profiles = profiles;
        this.users = users;
        this.forms = forms;
        this.json = json;
    }

    /** 저장한 값. 아직 없으면 null */
    JsonNode saved(Long threadId) {
        return docs.findFirstByThreadIdAndDocTypeOrderByDocIdDesc(threadId, ThreadDoc.ANSWERS)
                .map(d -> json.readTree(d.getContent())).orElse(null);
    }

    /** 아직 적지 않은 공통 칸에 미리 넣어 줄 값: 프로필(생년월일·성별) → 내 이전 스레드 공통 값 → 로그인 계정 이메일 */
    Map<String, String> fromProfile(Long userId, Long threadId) {
        var profile = profiles.get(userId);
        Map<String, String> out = new LinkedHashMap<>();
        if (profile.birthDate() != null) out.put("생년월일", profile.birthDate().toString());
        if (profile.gender() != null) out.put("성별", profile.gender());
        for (String content : docs.recentAnswers(userId, threadId)) {
            JsonNode common = json.readTree(content).path("common");
            for (String key : COMMON) {
                String value = common.path(key).asString("").strip();
                if (!value.isEmpty()) out.putIfAbsent(key, value);
            }
            if (out.size() == COMMON.size()) break;
        }
        if (!out.containsKey("이메일")) {
            users.findById(userId).map(User::getEmail).map(String::strip)
                    .filter(e -> !e.isEmpty()).ifPresent(e -> out.put("이메일", e));
        }
        return out;
    }

    @Transactional
    AnswersSaved save(Long userId, Long threadId, AnswersRequest request) {
        DocThread thread = ready(userId, threadId, request.updatedAt());
        JsonNode form = form(threadId);

        ObjectNode answers = json.createObjectNode();
        answers.put("applicantType", type(form, request.applicantType()));
        fill(answers.putObject("common"), request.common(), fields(form, true));
        fill(answers.putObject("values"), request.values(), fields(form, false));
        reply(answers, saved(threadId), request.replies());

        store(threadId, answers);
        if (request.sections() != null) edit(threadId, request.sections());
        thread.touch();
        return new AnswersSaved(thread.getUpdatedAt(), answers);
    }

    /** 승인. 서술 칸이 없는 양식도 있어서 초안이 없어도 된다 */
    @Transactional
    Confirmed confirm(Long userId, Long threadId, OffsetDateTime updatedAt) {
        DocThread thread = ready(userId, threadId, updatedAt);
        form(threadId);
        thread.finish();
        return new Confirmed(thread.getUpdatedAt(), thread.getStatus());
    }

    /** 고쳐도 되는 내 스레드. 아니면 여기서 멈춘다 */
    private DocThread ready(Long userId, Long threadId, OffsetDateTime updatedAt) {
        threads.lockUser(userId); // 두 화면에서 동시에 저장해도 하나씩 처리한다
        DocThread thread = threads.findByThreadIdAndUserId(threadId, userId).orElseThrow(() -> new ApiException(ErrorCode.NOT_FOUND));
        if (forms.running.contains(threadId)) throw new ApiException(ErrorCode.ALREADY_RUNNING); // 양식을 읽거나 글을 쓰는 중
        if (!thread.getUpdatedAt().toInstant().equals(updatedAt.toInstant())) throw new ApiException(ErrorCode.VERSION_CONFLICT);
        return thread;
    }

    private JsonNode form(Long threadId) {
        return docs.findFirstByThreadIdAndDocTypeOrderByDocIdDesc(threadId, ThreadDoc.FORM)
                .map(d -> json.readTree(d.getContent()))
                .orElseThrow(() -> new ApiException(ErrorCode.INVALID_INPUT, "양식을 먼저 올려 주세요."));
    }

    /** 직접 고친 글을 가장 최근 초안에 덮어쓴다. 다시 쓰기를 해야 새 버전이 생긴다 */
    private void edit(Long threadId, Map<String, String> texts) {
        ThreadDoc latest = docs.findFirstByThreadIdAndDocTypeOrderByDocIdDesc(threadId, ThreadDoc.DRAFT)
                .orElseThrow(() -> new ApiException(ErrorCode.INVALID_INPUT));
        JsonNode draft = json.readTree(latest.getContent());
        Map<String, ObjectNode> sections = new HashMap<>();
        draft.path("sections").forEach(s -> sections.put(s.path("fieldId").asString(""), (ObjectNode) s));
        texts.forEach((id, text) -> {
            ObjectNode section = sections.get(id);
            if (section == null || text == null) throw new ApiException(ErrorCode.INVALID_INPUT);
            check("초안", text, MAX_TEXT);
            // 고친 글은 AI가 검토하지 않았으므로 표시해 둔다
            if (!text.equals(section.path("text").asString(""))) {
                section.put("text", text).put("edited", true);
                section.remove("raw"); // 값을 넣기 전의 글과 달라졌다
            }
        });
        latest.rewrite(json.writeValueAsString(draft));
    }

    /** 스레드마다 하나만 두고 덮어쓴다. 부르기 전에 내 스레드인지 확인하고 회원 줄을 잠가야 한다 */
    void store(Long threadId, JsonNode answers) {
        String content = json.writeValueAsString(answers);
        docs.findFirstByThreadIdAndDocTypeOrderByDocIdDesc(threadId, ThreadDoc.ANSWERS).ifPresentOrElse(
                d -> d.rewrite(content),
                () -> docs.save(new ThreadDoc(threadId, ThreadDoc.ANSWERS, 1, content, null)));
    }

    /** 질문은 서버에 저장된 것을 그대로 두고 답만 바꾼다 */
    private static void reply(ObjectNode answers, JsonNode old, List<String> replies) {
        var questions = answers.putArray("questions");
        if (old != null) old.path("questions").forEach(q -> questions.add(q.deepCopy()));
        answers.put("asked", old != null && old.path("asked").asBoolean(false));
        if (replies == null) return;
        if (replies.size() != questions.size()) throw new ApiException(ErrorCode.INVALID_INPUT);
        for (int i = 0; i < replies.size(); i++) {
            String text = replies.get(i) == null ? "" : replies.get(i).strip();
            check("질문의 답", text, MAX_REPLY);
            ((ObjectNode) questions.get(i)).put("answer", text);
        }
    }

    /** 고르지 않았으면 null */
    private static String type(JsonNode form, String type) {
        if (type == null || type.isBlank()) return null;
        for (JsonNode t : form.path("applicantTypes")) if (t.asString().equals(type)) return type;
        throw new ApiException(ErrorCode.INVALID_INPUT);
    }

    /** 값을 받아도 되는 칸(USER)만 모은다: 저장할 이름 → 화면에 보이는 칸 이름. common이면 여러 서식이 함께 쓰는 값 */
    private static Map<String, String> fields(JsonNode form, boolean common) {
        Map<String, String> out = new HashMap<>();
        for (JsonNode f : form.path("fields")) {
            String shared = f.path("common").asString("");
            if (!"USER".equals(f.path("fillBy").asString("")) || shared.isEmpty() == common) continue;
            out.put(common ? shared : f.path("fieldId").asString(), common ? shared : f.path("label").asString(""));
        }
        return out;
    }

    private static void fill(ObjectNode to, Map<String, String> values, Map<String, String> allowed) {
        if (values == null) return;
        values.forEach((key, value) -> {
            String label = allowed.get(key);
            if (label == null || value == null) throw new ApiException(ErrorCode.INVALID_INPUT); // 서명, 주민등록번호 칸도 여기서 막힌다
            check("'" + label + "' 칸", value, MAX_LENGTH);
            to.put(key, value.strip()); // 지운 값도 빈 글자로 남겨, 프로필 값이 다시 채워지지 않게 한다
        });
    }

    /** where는 어디가 문제인지 알려 줄 말. 적은 값은 안내에 넣지 않는다 */
    static void check(String where, String value, int max) {
        if (value.length() > max) throw new ApiException(ErrorCode.INVALID_INPUT, where + "에는 " + max + "자까지 적을 수 있어요.");
        // 법인등록번호는 주민등록번호와 모양이 같아서 그 칸은 넘어간다. 양식마다 띄어쓰기가 다르다
        if (!where.replaceAll("\\s", "").contains("법인등록번호") && RRN.matcher(value).find() || ACCOUNT.matcher(value).find())
            throw new ApiException(ErrorCode.INVALID_INPUT, where + "에 주민등록번호나 계좌번호 같은 숫자가 있어요. 저장하지 않으니 지우고, 원본 양식에 직접 적어 주세요.");
    }
}
