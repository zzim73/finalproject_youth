package com.youth.backend.thread;

import com.jayway.jsonpath.JsonPath;
import com.sun.net.httpserver.HttpServer;
import com.youth.backend.user.User;
import com.youth.backend.user.UserRepository;
import jakarta.persistence.EntityManager;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;
import org.springframework.test.web.servlet.request.RequestPostProcessor;
import org.springframework.transaction.annotation.Transactional;

import java.io.IOException;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.csrf;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** 진짜 Python 대신 흉내 내는 서버로 질문과 초안을 본다. AI는 부르지 않고, DB는 끝나면 되돌린다 */
@SpringBootTest(properties = {"ai.key=test-key", "thread.draft-timeout=2s"})
@AutoConfigureMockMvc
@Transactional
class ThreadDraftTest {
    static final String FORM = """
            {"notice":{"title":"공고"},"criteria":[],"applicantTypes":["청년","고령자"],
             "forms":[{"name":"신청서","types":[]},{"name":"고령자 서식","types":["고령자"]}],"fields":[
              {"fieldId":"f1","form":"신청서","label":"성명","fillBy":"USER","common":"성명"},
              {"fieldId":"f2","form":"신청서","label":"월세","fillBy":"USER","common":null},
              {"fieldId":"f3","form":"신청서","label":"신청 사유","fillBy":"AI","maxLength":30},
              {"fieldId":"f4","form":"고령자 서식","label":"건강 상태","fillBy":"AI","maxLength":null}]}""";
    static final String QUESTIONS = """
            {"questions":[{"fieldId":"f3","question":"왜 신청하나요?","example":"예시"},{"fieldId":"f9","question":"없는 칸","example":""}]}""";
    static final String DRAFT = """
            {"questions":[],"skippedFields":[],"sections":[{"fieldId":"f3","text":"{성명}은 매달 {월세}을 냅니다. {직장}"}],
             "review":[{"fieldId":"f3","criterion":"답에 없는 내용을 쓰지 않음","passed":false,"details":["{월세}가 큼"]}]}""";
    static final HttpServer python = fakePython();
    static volatile String reply, gotKey, gotBody;
    static volatile int code, calls;

    @Autowired MockMvc mvc;
    @Autowired UserRepository users;
    @Autowired JdbcClient db;
    @Autowired EntityManager em;
    @Autowired ThreadFormService forms;
    RequestPostProcessor me, other;
    long thread;

    @DynamicPropertySource
    static void settings(DynamicPropertyRegistry r) {
        r.add("ai.url", () -> "http://localhost:" + python.getAddress().getPort());
    }

    static HttpServer fakePython() {
        try {
            HttpServer s = HttpServer.create(new InetSocketAddress(InetAddress.getLoopbackAddress(), 0), 0);
            s.createContext("/internal/ai/", x -> {
                calls++;
                gotKey = x.getRequestHeaders().getFirst("X-Internal-Key");
                gotBody = new String(x.getRequestBody().readAllBytes(), StandardCharsets.UTF_8);
                byte[] out = reply.getBytes(StandardCharsets.UTF_8);
                x.getResponseHeaders().set("Content-Type", "application/json");
                x.sendResponseHeaders(code, out.length);
                x.getResponseBody().write(out);
                x.close();
            });
            s.start();
            return s;
        } catch (IOException e) {
            throw new IllegalStateException(e);
        }
    }

    @AfterAll
    static void stop() {
        python.stop(0);
    }

    @BeforeEach
    void 양식을_올린_스레드() {
        code = 200;
        calls = 0;
        Long id = users.saveAndFlush(new User("draft-me@example.com", "시험", "hash")).getUserId();
        me = ThreadAnswerTest.loggedIn(id);
        other = ThreadAnswerTest.loggedIn(users.saveAndFlush(new User("draft-other@example.com", "시험", "hash")).getUserId());
        thread = db.sql("insert into thread (user_id, thread_type, title, status) values (?, 'HOUSING', '시험', 'OPEN') returning thread_id")
                .param(id).query(Long.class).single();
        db.sql("insert into thread_doc (thread_id, version, doc_type, content) values (?, 1, 'FORM', ?)").params(thread, FORM).update();
    }

    /** 실제로는 요청마다 DB에서 따로 읽는다 */
    void fresh() {
        em.flush();
        em.clear();
    }

    String detail() throws Exception {
        fresh();
        return mvc.perform(get("/api/threads/" + thread).with(me)).andExpect(status().isOk()).andReturn().getResponse().getContentAsString();
    }

    ResultActions send(RequestPostProcessor who, String path, String at) throws Exception {
        fresh();
        return mvc.perform(post("/api/threads/" + thread + path).with(who).with(csrf()).contentType(MediaType.APPLICATION_JSON)
                .content("{\"updatedAt\":\"" + at + "\"}"));
    }

    ResultActions send(String path) throws Exception {
        return send(me, path, JsonPath.read(detail(), "$.updatedAt"));
    }

    ResultActions save(String type, String replies) throws Exception {
        String at = JsonPath.read(detail(), "$.updatedAt");
        fresh();
        return mvc.perform(put("/api/threads/" + thread + "/answers").with(me).with(csrf()).contentType(MediaType.APPLICATION_JSON).content(
                "{\"updatedAt\":\"%s\",\"applicantType\":\"%s\",\"common\":{\"성명\":\"홍길동\"},\"values\":{\"f2\":\"45만원\"},\"replies\":%s}".formatted(at, type, replies)));
    }

    /** 질문을 만들고 답까지 저장한 상태 */
    void answered(String text) throws Exception {
        save("청년", "null").andExpect(status().isOk());
        reply = QUESTIONS;
        send("/questions").andExpect(status().isOk());
        save("청년", "[\"" + text + "\"]").andExpect(status().isOk());
    }

    @Test
    void 고른_유형의_서술_칸만_묻고_값은_보내지_않는다() throws Exception {
        save("청년", "null").andExpect(status().isOk());
        reply = QUESTIONS;
        send("/questions").andExpect(status().isOk()).andExpect(jsonPath("$.answers.questions.length()").value(1))
                .andExpect(jsonPath("$.answers.questions[0].fieldId").value("f3")).andExpect(jsonPath("$.draft").isEmpty());
        assertThat(gotKey).isEqualTo("test-key");
        assertThat((List<String>) JsonPath.read(gotBody, "$.fields[*].fieldId")).containsExactly("f3");
        assertThat((List<String>) JsonPath.read(gotBody, "$.slots")).containsExactly("성명", "월세");
        assertThat(gotBody).doesNotContain("홍길동", "45만원");

        send("/questions").andExpect(status().isOk()); // 이미 있으면 AI를 다시 부르지 않는다
        assertThat(calls).isEqualTo(1);
        assertThat((String) JsonPath.read(detail(), "$.answers.questions[0].question")).isEqualTo("왜 신청하나요?");
    }

    @Test
    void 유형을_바꾸면_없는_칸만_더_묻고_답은_남긴다() throws Exception {
        answered("월세 때문에");
        save("고령자", "[\"월세 때문에\"]").andExpect(status().isOk());
        send("/drafts").andExpect(status().isBadRequest()).andExpect(jsonPath("$.message").value("질문을 먼저 만들어 주세요."));
        reply = "{\"questions\":[{\"fieldId\":\"f4\",\"question\":\"건강은?\",\"example\":\"\"}]}";
        send("/questions").andExpect(status().isOk()).andExpect(jsonPath("$.answers.questions[0].answer").value("월세 때문에"))
                .andExpect(jsonPath("$.answers.questions[1].fieldId").value("f4"));
        assertThat((List<String>) JsonPath.read(gotBody, "$.fields[*].fieldId")).containsExactly("f4");
    }

    @Test
    void 초안의_자리에_값을_넣고_버전을_쌓는다() throws Exception {
        answered("저는 홍길동이고 월세가 부담돼요");
        reply = DRAFT;
        send("/drafts").andExpect(status().isOk()).andExpect(jsonPath("$.draft.version").value(1))
                .andExpect(jsonPath("$.draft.sections[0].text").value("홍길동은 매달 45만원을 냅니다. [확인 필요: 직장]"))
                .andExpect(jsonPath("$.draft.review[0].details[0]").value("45만원이 큼"));
        assertThat((String) JsonPath.read(gotBody, "$.answers[0].answer")).isEqualTo("저는 {성명}이고 월세가 부담돼요");
        assertThat((Boolean) JsonPath.read(gotBody, "$.asked")).isFalse();

        send("/drafts").andExpect(status().isOk()).andExpect(jsonPath("$.draft.version").value(2));
        assertThat((Boolean) JsonPath.read(gotBody, "$.asked")).isTrue();
        String after = detail();
        assertThat((List<Integer>) JsonPath.read(after, "$.drafts[*].version")).containsExactly(2, 1);
        assertThat((String) JsonPath.read(after, "$.answers.questions[0].answer")).contains("홍길동"); // 저장된 답은 그대로
    }

    @Test
    void 값을_넣어_글자_수를_넘으면_알린다() throws Exception {
        answered("답");
        db.sql("update thread_doc set content = replace(content, '\"maxLength\":30', '\"maxLength\":5') where thread_id = ? and doc_type = 'FORM'").param(thread).update();
        reply = DRAFT.replace("{성명}은 매달 {월세}을 냅니다. {직장}", "{월세}"); // 값을 넣어 5자
        send("/drafts").andExpect(jsonPath("$.draft.review.length()").value(1));
        db.sql("update thread_doc set content = replace(content, '45만원', '450000원') where thread_id = ? and doc_type = 'ANSWERS'").param(thread).update();
        send("/drafts").andExpect(jsonPath("$.draft.review[1].details[0]").value("5자를 넘음 (지금 7자)"));
    }

    @Test
    void 답이_부족하면_초안_대신_한_번만_더_묻는다() throws Exception {
        answered("힘들어요");
        reply = "{\"questions\":[{\"fieldId\":\"f3\",\"question\":\"무엇이 힘든가요?\",\"example\":\"\"}],\"sections\":[]}";
        send("/drafts").andExpect(status().isOk()).andExpect(jsonPath("$.draft").isEmpty())
                .andExpect(jsonPath("$.answers.questions[1].more").value(true));
        save("청년", "[\"힘들어요\"]").andExpect(status().isBadRequest()); // 답의 개수가 다르면 어긋난 것
        save("청년", "[\"힘들어요\",\"\"]").andExpect(status().isOk());
        reply = DRAFT;
        send("/drafts").andExpect(jsonPath("$.draft.version").value(1));
        assertThat((Boolean) JsonPath.read(gotBody, "$.asked")).isTrue();
        assertThat((List<?>) JsonPath.read(gotBody, "$.answers")).hasSize(2);
        assertThat((List<Boolean>) JsonPath.read(gotBody, "$.answers[*].more")).containsExactly(false, true);
    }

    @Test
    void 막아야_할_때는_AI를_부르지_않는다() throws Exception {
        String at = JsonPath.read(detail(), "$.updatedAt");
        send(other, "/questions", at).andExpect(status().isNotFound());
        send(other, "/drafts", at).andExpect(status().isNotFound());
        send(me, "/questions", "2020-01-01T00:00:00Z").andExpect(status().isConflict()).andExpect(jsonPath("$.code").value("VERSION_CONFLICT"));
        send("/drafts").andExpect(status().isBadRequest());
        forms.running.add(thread);
        try {
            send("/questions").andExpect(status().isConflict()).andExpect(jsonPath("$.code").value("ALREADY_RUNNING"));
            save("청년", "null").andExpect(status().isConflict()).andExpect(jsonPath("$.code").value("ALREADY_RUNNING"));
        } finally {
            forms.running.remove(thread);
        }
        assertThat(calls).isZero();

        answered("");
        send("/drafts").andExpect(status().isBadRequest()).andExpect(jsonPath("$.message").value("질문에 하나 이상 답해 주세요."));
        assertThat(calls).isEqualTo(1);
        save("청년", "[\"제 번호는 900101-1234567\"]").andExpect(status().isBadRequest());
        save("청년", "[\"" + "가".repeat(2001) + "\"]").andExpect(status().isBadRequest());
    }

    @Test
    void 실패하면_답은_남고_다시_할_수_있다() throws Exception {
        answered("월세 때문에");
        code = 502;
        reply = "{\"detail\":{\"code\":\"AI_FAILED\",\"message\":\"초안을 쓰지 못했어요. 다시 시도해 주세요.\"}}";
        send("/drafts").andExpect(status().isBadGateway()).andExpect(jsonPath("$.message").value("초안을 쓰지 못했어요. 다시 시도해 주세요."));
        assertThat(forms.running).isEmpty();
        String after = detail();
        assertThat((List<?>) JsonPath.read(after, "$.drafts")).isEmpty();
        assertThat((String) JsonPath.read(after, "$.answers.questions[0].answer")).isEqualTo("월세 때문에");
        code = 200;
        reply = DRAFT;
        send("/drafts").andExpect(status().isOk());
    }

    ResultActions edit(String sections) throws Exception {
        String at = JsonPath.read(detail(), "$.updatedAt");
        fresh();
        return mvc.perform(put("/api/threads/" + thread + "/answers").with(me).with(csrf()).contentType(MediaType.APPLICATION_JSON)
                .content("{\"updatedAt\":\"%s\",\"applicantType\":\"청년\",\"sections\":%s}".formatted(at, sections)));
    }

    ResultActions restore(int version) throws Exception {
        String at = JsonPath.read(detail(), "$.updatedAt");
        fresh();
        return mvc.perform(post("/api/threads/" + thread + "/drafts").with(me).with(csrf()).contentType(MediaType.APPLICATION_JSON)
                .content("{\"updatedAt\":\"%s\",\"baseVersion\":%d}".formatted(at, version)));
    }

    @Test
    void 고친_글은_다시_써도_남고_돌아갈_수_있다() throws Exception {
        answered("월세 때문에");
        reply = DRAFT;
        send("/drafts").andExpect(status().isOk());
        edit("{\"f3\":\"직접 고친 글\"}").andExpect(status().isOk());
        String after = detail();
        assertThat((List<Integer>) JsonPath.read(after, "$.drafts[*].version")).containsExactly(1); // 고치기는 새 버전을 만들지 않는다
        assertThat((String) JsonPath.read(after, "$.drafts[0].sections[0].text")).isEqualTo("직접 고친 글");
        assertThat((Boolean) JsonPath.read(after, "$.drafts[0].sections[0].edited")).isTrue();
        assertThat((String) JsonPath.read(after, "$.answers.questions[0].answer")).isEqualTo("월세 때문에"); // 답은 보내지 않으면 그대로

        send("/drafts").andExpect(jsonPath("$.draft.version").value(2)).andExpect(jsonPath("$.draft.sections[0].edited").doesNotExist());
        assertThat(gotBody).doesNotContain("직접 고친 글"); // 실제 값이 든 글은 AI에 보내지 않는다
        int before = calls;
        restore(1).andExpect(status().isOk()).andExpect(jsonPath("$.draft.version").value(3))
                .andExpect(jsonPath("$.draft.sections[0].text").value("직접 고친 글"));
        assertThat(calls).isEqualTo(before);
        assertThat((List<Integer>) JsonPath.read(detail(), "$.drafts[*].version")).containsExactly(3, 2, 1);
        restore(9).andExpect(status().isNotFound());
    }

    ResultActions chat(String said, String more) throws Exception {
        String at = JsonPath.read(detail(), "$.updatedAt");
        fresh();
        return mvc.perform(post("/api/threads/" + thread + "/drafts").with(me).with(csrf()).contentType(MediaType.APPLICATION_JSON)
                .content("{\"updatedAt\":\"%s\",\"instruction\":\"%s\"%s}".formatted(at, said, more)));
    }

    /** 서술 칸이 둘인 초안(f3, f4) */
    void twoDrafts() throws Exception {
        answered("월세 때문에");
        save("고령자", "[\"월세 때문에\"]").andExpect(status().isOk());
        reply = "{\"questions\":[{\"fieldId\":\"f4\",\"question\":\"건강은?\",\"example\":\"\"}]}";
        send("/questions").andExpect(status().isOk());
        reply = """
                {"questions":[],"skippedFields":[],"sections":[{"fieldId":"f3","text":"{성명}은 {월세}을 냅니다."},{"fieldId":"f4","text":"건강합니다. {월세}"}],
                 "review":[{"fieldId":"f3","criterion":"가","passed":false,"details":["f3 문제"]},{"fieldId":"f4","criterion":"가","passed":false,"details":["f4 문제"]}]}""";
        send("/drafts").andExpect(status().isOk());
    }

    @Test
    void 채팅으로_말한_칸만_고치고_값은_보내지_않는다() throws Exception {
        chat("짧게", "").andExpect(status().isBadRequest()); // 초안이 없음
        twoDrafts();
        reply = """
                {"questions":[],"sections":[{"fieldId":"f3","text":"{월세}이 부담입니다."},{"fieldId":"f9","text":"없는 칸"}],"skippedFields":[],
                 "review":[{"fieldId":"f3","criterion":"가","passed":true,"details":[]}],"reply":"{성명}님, 줄였어요."}""";
        chat("홍길동 이름은 빼고 45만원만 남겨 줘", "").andExpect(status().isOk()).andExpect(jsonPath("$.reply").value("홍길동님, 줄였어요."))
                .andExpect(jsonPath("$.draft.version").value(2)).andExpect(jsonPath("$.draft.changed[0]").value("f3"))
                .andExpect(jsonPath("$.draft.sections.length()").value(2))
                .andExpect(jsonPath("$.draft.sections[0].text").value("45만원이 부담입니다."))
                .andExpect(jsonPath("$.draft.sections[1].text").value("건강합니다. 45만원"))
                .andExpect(jsonPath("$.draft.review[0].details[0]").value("f4 문제")).andExpect(jsonPath("$.draft.review[1].passed").value(true));
        assertThat(gotBody).doesNotContain("홍길동", "45만원");
        assertThat((String) JsonPath.read(gotBody, "$.instruction")).isEqualTo("{성명} 이름은 빼고 {월세}만 남겨 줘");
        assertThat((String) JsonPath.read(gotBody, "$.sections[0].text")).isEqualTo("{성명}은 {월세}을 냅니다.");

        String after = detail();
        assertThat((List<String>) JsonPath.read(after, "$.chat.turns[*].who")).containsExactly("me", "ai");
        assertThat((Integer) JsonPath.read(after, "$.chat.turns[1].version")).isEqualTo(2);

        // 되묻기만 하면 새 글을 만들지 않는다. 앞의 말도 값을 가려서 보낸다
        reply = "{\"questions\":[],\"sections\":[],\"review\":[],\"skippedFields\":[],\"reply\":\"어느 칸인가요?\"}";
        chat("더 길게", "").andExpect(status().isOk()).andExpect(jsonPath("$.draft").isEmpty()).andExpect(jsonPath("$.reply").value("어느 칸인가요?"));
        assertThat(gotBody).doesNotContain("홍길동", "45만원");
        assertThat((List<?>) JsonPath.read(gotBody, "$.turns")).hasSize(2);
        assertThat((List<Integer>) JsonPath.read(detail(), "$.drafts[*].version")).containsExactly(2, 1);
        restore(1).andExpect(jsonPath("$.draft.sections[0].text").value("홍길동은 45만원을 냅니다."));
    }

    @Test
    void 채팅의_다른_숫자는_저장된_값으로_바꾸지_않는다() {
        var slots = Map.of("참여 인원", "30", "신청 금액", "500만원", "성명", "홍길동", "주소", "가상로 1");
        for (String same : List.of("300자로 줄여 주세요", "130명", "1,300원", "30,000원", "30.5점", "30자로 줄여 줘", "30 글자 이내", "1500만원"))
            assertThat(ThreadDraftService.hide(same, slots)).isEqualTo(same);
        // 저장된 값 그대로면 전처럼 가린다
        assertThat(ThreadDraftService.hide("30명이 500만원을 써요. 30.", slots)).isEqualTo("{참여 인원}명이 {신청 금액}을 써요. {참여 인원}.");
        assertThat(ThreadDraftService.hide("30 자녀", slots)).isEqualTo("{참여 인원} 자녀");
        // 이름과 주소는 일부만 겹쳐도 가린다
        assertThat(ThreadDraftService.hide("홍길동은 가상로 12", slots)).isEqualTo("{성명}은 {주소}2");
    }

    @Test
    void 직접_고친_글은_동의해야_가려서_보낸다() throws Exception {
        twoDrafts();
        save("고령자", "null").andExpect(status().isOk());
        String at = JsonPath.read(detail(), "$.updatedAt");
        fresh();
        mvc.perform(put("/api/threads/" + thread + "/answers").with(me).with(csrf()).contentType(MediaType.APPLICATION_JSON).content(
                "{\"updatedAt\":\"%s\",\"applicantType\":\"고령자\",\"common\":{\"성명\":\"홍길동\"},\"sections\":{\"f3\":\"홍길동이 직접 고침\"}}".formatted(at))).andExpect(status().isOk());
        int before = calls;
        chat("더 짧게", "").andExpect(status().isBadRequest());
        assertThat(calls).isEqualTo(before);
        assertThat((Object) JsonPath.read(detail(), "$.chat")).isNull();

        reply = "{\"questions\":[],\"sections\":[{\"fieldId\":\"f4\",\"text\":\"튼튼합니다.\"}],\"review\":[],\"skippedFields\":[],\"reply\":\"네\"}";
        chat("더 짧게", ",\"agreed\":true").andExpect(status().isOk())
                .andExpect(jsonPath("$.draft.sections[0].text").value("홍길동이 직접 고침")).andExpect(jsonPath("$.draft.sections[0].edited").value(true));
        assertThat((String) JsonPath.read(gotBody, "$.sections[0].text")).isEqualTo("{성명}이 직접 고침");
        chat("한 번 더", "").andExpect(status().isOk()); // 동의는 한 번만 받는다
    }

    @Test
    void 채팅이_실패하거나_막히면_아무것도_남기지_않는다() throws Exception {
        twoDrafts();
        int before = calls;
        chat(" ", "").andExpect(status().isBadRequest());
        chat("900101-1234567 넣어 줘", "").andExpect(status().isBadRequest());
        chat("가".repeat(1001), "").andExpect(status().isBadRequest());
        assertThat(calls).isEqualTo(before);
        code = 502;
        reply = "{}";
        chat("짧게", "").andExpect(status().isBadGateway());
        String after = detail();
        assertThat((Object) JsonPath.read(after, "$.chat")).isNull();
        assertThat((List<?>) JsonPath.read(after, "$.drafts")).hasSize(1);
        assertThat(forms.running).isEmpty();
    }

    @Test
    void 저장된_값은_긴_것부터_한_번에_가린다() {
        assertThat(ThreadDraftService.hide("서울시 마포구 서울시 {구} 3명", Map.of("시", "서울시", "주소", "서울시 마포구", "수", "3", "구", "구}")))
                .isEqualTo("{주소} {시} {구} 3명");
    }

    @Test
    void 고칠_수_없는_글은_막는다() throws Exception {
        edit("{\"f3\":\"글\"}").andExpect(status().isBadRequest()); // 초안이 없음
        answered("월세 때문에");
        reply = DRAFT;
        send("/drafts").andExpect(status().isOk());
        edit("{\"f1\":\"없는 칸\"}").andExpect(status().isBadRequest());
        edit("{\"f3\":\"900101-1234567\"}").andExpect(status().isBadRequest());
        edit("{\"f3\":\"" + "가".repeat(10_001) + "\"}").andExpect(status().isBadRequest());
    }

    @Test
    void 승인하면_저장_완료이고_고치면_작성_중() throws Exception {
        send(other, "/confirm", JsonPath.read(detail(), "$.updatedAt")).andExpect(status().isNotFound());
        send(me, "/confirm", "2020-01-01T00:00:00Z").andExpect(status().isConflict());
        String done = send("/confirm").andExpect(status().isOk()).andExpect(jsonPath("$.status").value("DONE")).andReturn().getResponse().getContentAsString();
        String after = detail();
        assertThat((String) JsonPath.read(after, "$.status")).isEqualTo("DONE");
        // 받은 시각으로 바로 이어서 할 수 있다
        send(me, "/confirm", JsonPath.read(done, "$.updatedAt")).andExpect(status().isOk());
        save("청년", "null").andExpect(status().isOk());
        assertThat((String) JsonPath.read(detail(), "$.status")).isEqualTo("OPEN");

        db.sql("delete from thread_doc where thread_id = ?").param(thread).update();
        send("/confirm").andExpect(status().isBadRequest()).andExpect(jsonPath("$.message").value("양식을 먼저 올려 주세요."));
    }

    @Test
    void 조사를_값에_맞춘다() {
        var v = Map.of("집", "서울", "구", "마포구", "월세", "45만원", "수", "3", "영어", "Cafe", "값", "$1");
        assertThat(ThreadDraftService.fill("{집}으로 {구}으로 {월세}로 {수}가 {구}은 {구}이고 {영어}를 { 집 }과 {값}", v))
                .isEqualTo("서울로 마포구로 45만원으로 3이 마포구는 마포구이고 Cafe를 서울과 $1");
        assertThat(ThreadDraftService.fill("{없음}을 {}", v)).isEqualTo("[확인 필요: 없음]을 [확인 필요: 값]");
    }
}
