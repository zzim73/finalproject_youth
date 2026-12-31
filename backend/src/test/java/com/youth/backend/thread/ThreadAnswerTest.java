package com.youth.backend.thread;

import com.jayway.jsonpath.JsonPath;
import com.youth.backend.user.User;
import com.youth.backend.user.UserRepository;
import jakarta.persistence.EntityManager;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;
import org.springframework.test.web.servlet.request.RequestPostProcessor;
import org.springframework.transaction.annotation.Transactional;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.authentication;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.csrf;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** 가상 인물의 값을 임시저장해 본다. DB는 끝나면 되돌린다 */
@SpringBootTest
@AutoConfigureMockMvc
@Transactional
class ThreadAnswerTest {
    static final String FORM = """
            {"applicantTypes":["대학생","청년"],"fields":[
              {"fieldId":"f1","label":"성명","fillBy":"USER","common":"성명"},
              {"fieldId":"f2","label":"확약자 성명","fillBy":"USER","common":"성명"},
              {"fieldId":"f3","label":"기업명","fillBy":"USER","common":null},
              {"fieldId":"f4","label":"법인등록번호","fillBy":"USER","common":null},
              {"fieldId":"f6","label":"법인명","fillBy":"USER","common":null},
              {"fieldId":"f7","label":"법인 등록번호","fillBy":"USER","common":null},
              {"fieldId":"f5","label":"주민등록번호","fillBy":"SELF","common":null}]}""";

    @Autowired MockMvc mvc;
    @Autowired UserRepository users;
    @Autowired JdbcClient db;
    @Autowired EntityManager em;
    RequestPostProcessor me, other;
    long thread;

    @BeforeEach
    void 양식을_올린_스레드() {
        Long id = users.saveAndFlush(new User("answer-me@example.com", "시험", "hash")).getUserId();
        me = loggedIn(id);
        other = loggedIn(users.saveAndFlush(new User("answer-other@example.com", "시험", "hash")).getUserId());
        db.sql("insert into user_profile (user_id, birth_date, gender, email_alert, updated_at) values (?, '2000-01-02', '여성', false, now())").param(id).update();
        thread = db.sql("insert into thread (user_id, thread_type, title, status) values (?, 'HOUSING', '시험', 'DONE') returning thread_id")
                .param(id).query(Long.class).single();
        db.sql("insert into thread_doc (thread_id, version, doc_type, content) values (?, 1, 'FORM', ?)").params(thread, FORM).update();
    }

    static RequestPostProcessor loggedIn(Long id) {
        return authentication(UsernamePasswordAuthenticationToken.authenticated(id, null, List.of()));
    }

    /** 앞의 저장을 DB에 쓰고 새로 읽게 한다: 실제로는 요청마다 따로 읽는다 */
    String detail() throws Exception {
        em.flush();
        em.clear();
        return mvc.perform(get("/api/threads/" + thread).with(me)).andExpect(status().isOk()).andReturn().getResponse().getContentAsString();
    }

    ResultActions save(RequestPostProcessor who, String updatedAt, String type, String common, String values) throws Exception {
        String body = "{\"updatedAt\":\"%s\",\"applicantType\":%s,\"common\":%s,\"values\":%s}".formatted(updatedAt, type, common, values);
        return mvc.perform(put("/api/threads/" + thread + "/answers").with(who).with(csrf()).contentType(MediaType.APPLICATION_JSON).content(body));
    }

    String now() throws Exception {
        return JsonPath.read(detail(), "$.updatedAt");
    }

    @Test
    void 저장한_값이_남고_이어서_고친다() throws Exception {
        String before = detail();
        assertThat((Object) JsonPath.read(before, "$.answers")).isNull();
        assertThat((String) JsonPath.read(before, "$.profile.생년월일")).isEqualTo("2000-01-02");

        String first = save(me, now(), "\"청년\"", "{\"성명\":\" 홍길동 \"}", "{\"f3\":\"가상 회사\"}").andExpect(status().isOk())
                .andReturn().getResponse().getContentAsString();
        String after = detail();
        assertThat((String) JsonPath.read(after, "$.answers.applicantType")).isEqualTo("청년");
        assertThat((String) JsonPath.read(after, "$.answers.common.성명")).isEqualTo("홍길동");
        assertThat((String) JsonPath.read(after, "$.answers.values.f3")).isEqualTo("가상 회사");
        assertThat((String) JsonPath.read(after, "$.status")).isEqualTo("OPEN"); // 저장 완료였어도 고치면 작성 중

        // 응답으로 받은 시각으로 바로 이어서 저장할 수 있다
        save(me, JsonPath.read(first, "$.updatedAt"), "null", "{\"성명\":\"\"}", "{}").andExpect(status().isOk());
        after = detail();
        assertThat((Object) JsonPath.read(after, "$.answers.applicantType")).isNull();
        assertThat((String) JsonPath.read(after, "$.answers.common.성명")).isEmpty();
        assertThat(db.sql("select count(*) from thread_doc where thread_id = ? and doc_type = 'ANSWERS'").param(thread).query(Long.class).single()).isEqualTo(1);
    }

    @Test
    void 다른_곳에서_먼저_고쳤으면_막는다() throws Exception {
        String old = now();
        save(me, old, "null", "{}", "{\"f3\":\"먼저\"}").andExpect(status().isOk());
        em.flush();
        em.clear();
        save(me, old, "null", "{}", "{\"f3\":\"나중\"}").andExpect(status().isConflict()).andExpect(jsonPath("$.code").value("VERSION_CONFLICT"));
        assertThat((String) JsonPath.read(detail(), "$.answers.values.f3")).isEqualTo("먼저");
    }

    @Test
    void 받으면_안_되는_값은_저장하지_않는다() throws Exception {
        String at = now();
        save(other, at, "null", "{}", "{}").andExpect(status().isNotFound());
        save(me, at, "null", "{}", "{\"f5\":\"900101-1234567\"}").andExpect(status().isBadRequest()); // 직접 작성할 칸
        save(me, at, "null", "{}", "{\"f1\":\"홍길동\"}").andExpect(status().isBadRequest());         // 공통으로 받는 칸
        save(me, at, "null", "{\"성명\":\"홍길동 900101-1234567\"}", "{}").andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.message").value(org.hamcrest.Matchers.startsWith("'성명' 칸에 주민등록번호"))); // 어느 칸인지 알려 준다
        save(me, at, "null", "{}", "{\"f3\":\"국민은행 123456-78-901234\"}").andExpect(status().isBadRequest());
        save(me, at, "null", "{}", "{\"f3\":\"" + "가".repeat(501) + "\"}").andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.message").value("'기업명' 칸에는 500자까지 적을 수 있어요."));
        save(me, at, "\"없는 유형\"", "{}", "{}").andExpect(status().isBadRequest());
        assertThat((Object) JsonPath.read(detail(), "$.answers")).isNull();

        save(me, at, "null", "{}", "{\"f6\":\"110111-1234567\"}").andExpect(status().isBadRequest()); // 법인명 등 다른 칸은 막는다
        save(me, at, "null", "{}", "{\"f4\":\"110111-1234567\"}").andExpect(status().isOk()); // 법인등록번호는 받는다
        save(me, now(), "null", "{}", "{\"f7\":\"110111-1234567\"}").andExpect(status().isOk()); // 띄어 쓴 칸도 받는다
        save(me, now(), "null", "{}", "{\"f3\":\"농협은행 2026-12-26-123456\"}").andExpect(status().isBadRequest()); // 날짜로 시작하는 계좌번호
        save(me, now(), "null", "{}", "{\"f3\":\"은행 대출 상담 2026-12-26\"}").andExpect(status().isOk()); // 날짜는 계좌번호가 아니다
    }

    @Test
    void 양식이_없으면_저장할_수_없다() throws Exception {
        db.sql("delete from thread_doc where thread_id = ?").param(thread).update();
        save(me, now(), "null", "{}", "{}").andExpect(status().isBadRequest()).andExpect(jsonPath("$.message").value("양식을 먼저 올려 주세요."));
    }

    @Test
    void 이전_스레드의_공통_값과_계정_이메일을_미리_채운다() throws Exception {
        // 다른 스레드가 없을 때는 프로필(생년월일·성별)과 로그인 계정 이메일만 채운다
        String initial = detail();
        assertThat((String) JsonPath.read(initial, "$.profile.생년월일")).isEqualTo("2000-01-02");
        assertThat((String) JsonPath.read(initial, "$.profile.성별")).isEqualTo("여성");
        assertThat((String) JsonPath.read(initial, "$.profile.이메일")).isEqualTo("answer-me@example.com");

        Long myId = db.sql("select user_id from thread where thread_id = ?").param(thread).query(Long.class).single();
        Long otherId = users.findByEmail("answer-other@example.com").orElseThrow().getUserId();

        // 내 예전 스레드(성명·주소·생년월일), 내 더 최근 스레드(전화번호·이메일), 남의 스레드(성명·주소)를 만든다
        long older = db.sql("insert into thread (user_id, thread_type, title, status, updated_at) values (?, 'HOUSING', '예전', 'OPEN', now() - interval '2 hours') returning thread_id")
                .param(myId).query(Long.class).single();
        db.sql("insert into thread_doc (thread_id, version, doc_type, content) values (?, 1, 'ANSWERS', ?)")
                .params(older, "{\"common\":{\"성명\":\"김가상\",\"주소\":\"서울시 마포구 1\",\"생년월일\":\"1990-01-01\",\"전화번호\":\"010-1111-1111\"}}").update();

        long recent = db.sql("insert into thread (user_id, thread_type, title, status, updated_at) values (?, 'POLICY', '최근', 'DONE', now() - interval '1 hour') returning thread_id")
                .param(myId).query(Long.class).single();
        db.sql("insert into thread_doc (thread_id, version, doc_type, content) values (?, 1, 'ANSWERS', ?)")
                .params(recent, "{\"common\":{\"전화번호\":\"010-9999-9999\",\"이메일\":\"apply@example.com\",\"성명\":\"\"}}").update();

        long alien = db.sql("insert into thread (user_id, thread_type, title, status, updated_at) values (?, 'HOUSING', '남의글', 'OPEN', now()) returning thread_id")
                .param(otherId).query(Long.class).single();
        db.sql("insert into thread_doc (thread_id, version, doc_type, content) values (?, 1, 'ANSWERS', ?)")
                .params(alien, "{\"common\":{\"성명\":\"남의이름\",\"주소\":\"남의주소\"}}").update();

        String after = detail();
        assertThat((String) JsonPath.read(after, "$.profile.생년월일")).isEqualTo("2000-01-02"); // 프로필이 이전 스레드보다 우선
        assertThat((String) JsonPath.read(after, "$.profile.성별")).isEqualTo("여성");
        assertThat((String) JsonPath.read(after, "$.profile.성명")).isEqualTo("김가상");       // 최근 스레드의 빈 값과 남의 스레드는 무시하고 예전 스레드 값을 가져온다
        assertThat((String) JsonPath.read(after, "$.profile.주소")).isEqualTo("서울시 마포구 1");
        assertThat((String) JsonPath.read(after, "$.profile.전화번호")).isEqualTo("010-9999-9999"); // 최근 스레드 값이 예전 스레드보다 우선
        assertThat((String) JsonPath.read(after, "$.profile.이메일")).isEqualTo("apply@example.com"); // 이전 스레드 이메일이 계정 이메일보다 우선
    }
}
