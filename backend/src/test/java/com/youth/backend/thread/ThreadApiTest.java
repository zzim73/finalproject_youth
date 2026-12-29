package com.youth.backend.thread;

import com.jayway.jsonpath.JsonPath;
import com.youth.backend.user.User;
import com.youth.backend.user.UserRepository;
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

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.authentication;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.csrf;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** 시험용 회원 두 명과 공고로 스레드를 열고 본 뒤 되돌린다(@Transactional) */
@SpringBootTest
@AutoConfigureMockMvc
@Transactional
class ThreadApiTest {
    @Autowired MockMvc mvc;
    @Autowired UserRepository users;
    @Autowired JdbcClient db;
    RequestPostProcessor me, other;

    @BeforeEach
    void 회원_두_명과_공고() {
        me = loggedIn("thread-me@example.com");
        other = loggedIn("thread-other@example.com");
        house("t:a1", "A", "가".repeat(150));
        house("t:a2", "A", "같은 공고의 다른 단지");
        house("t:b1", "B", "다른 공고");
        item("t:p1", "policy", "정책");
        item("t:r1", "recruit", "채용 공고");
    }

    RequestPostProcessor loggedIn(String email) {
        Long id = users.saveAndFlush(new User(email, "시험", "hash")).getUserId();
        return authentication(UsernamePasswordAuthenticationToken.authenticated(id, null, List.of()));
    }

    void item(String id, String source, String title) {
        db.sql("insert into item (item_id, source, category, title) values (?, ?, '시험', ?)").params(id, source, title).update();
    }

    void house(String id, String notice, String title) {
        item(id, "housing_rent", title);
        db.sql("insert into housing_rent (item_id, pblanc_id) values (?, ?)").params(id, "thread-test-" + notice).update();
    }

    ResultActions open(RequestPostProcessor who, String itemId, String type) throws Exception {
        return mvc.perform(post("/api/threads").with(who).with(csrf()).contentType(MediaType.APPLICATION_JSON)
                .content("{\"itemId\":\"" + itemId + "\",\"threadType\":\"" + type + "\"}"));
    }

    int opened(RequestPostProcessor who, String itemId, int status) throws Exception {
        return opened(who, itemId, "HOUSING", status);
    }

    int opened(RequestPostProcessor who, String itemId, String type, int status) throws Exception {
        String body = open(who, itemId, type).andExpect(status().is(status))
                .andExpect(jsonPath("$.status").value("OPEN")).andReturn().getResponse().getContentAsString();
        return JsonPath.read(body, "$.threadId");
    }

    @Test
    void 같은_공고는_하나만_만든다() throws Exception {
        int first = opened(me, "t:a1", 201);
        assertEquals(first, opened(me, "t:a1", 200));
        assertEquals(first, opened(me, "t:a2", 200)); // 같은 공고의 다른 단지
        assertNotEquals(first, opened(me, "t:b1", 201));
        assertNotEquals(first, opened(other, "t:a1", 201)); // 회원마다 따로
    }

    @Test
    void 정책도_하나만_만든다() throws Exception {
        int first = opened(me, "t:p1", "POLICY", 201);
        assertEquals(first, opened(me, "t:p1", "POLICY", 200));
        assertNotEquals(first, opened(other, "t:p1", "POLICY", 201));
        mvc.perform(get("/api/threads/" + first).with(me)).andExpect(status().isOk())
                .andExpect(jsonPath("$.threadType").value("POLICY")).andExpect(jsonPath("$.itemId").value("t:p1"));
    }

    @Test
    void 내_것만_보인다() throws Exception {
        int mine = opened(me, "t:a1", 201);
        mvc.perform(get("/api/threads/" + mine).with(me)).andExpect(status().isOk())
                .andExpect(jsonPath("$.itemId").value("t:a1"))
                .andExpect(jsonPath("$.title").value("가".repeat(99) + "…"));
        mvc.perform(get("/api/threads").with(me)).andExpect(jsonPath("$.items[0].threadId").value(mine));

        mvc.perform(get("/api/threads/" + mine).with(other)).andExpect(status().isNotFound())
                .andExpect(jsonPath("$.code").value("NOT_FOUND"));
        mvc.perform(get("/api/threads").with(other)).andExpect(jsonPath("$.items").isEmpty());
    }

    @Test
    void 목록은_최근_것부터_나눠서_준다() throws Exception {
        int old = opened(me, "t:a1", 201), recent = opened(me, "t:b1", 201);
        mvc.perform(get("/api/threads?size=1").with(me)).andExpect(jsonPath("$.items.length()").value(1))
                .andExpect(jsonPath("$.items[0].threadId").value(recent)).andExpect(jsonPath("$.nextCursor").value("1"));
        mvc.perform(get("/api/threads?size=1&cursor=1").with(me)).andExpect(jsonPath("$.items[0].threadId").value(old))
                .andExpect(jsonPath("$.nextCursor").isEmpty());
    }

    @Test
    void 잘못된_요청() throws Exception {
        open(me, "t:p1", "HOUSING").andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.message").value("공고와 문서 종류가 맞지 않아요."));
        open(me, "t:a1", "POLICY").andExpect(status().isBadRequest());
        open(me, "t:r1", "POLICY").andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.message").value("지금은 주거 공고와 청년 정책만 문서를 만들 수 있어요."));
        open(me, "t:a1", "COVER_LETTER").andExpect(status().isBadRequest());
        open(me, "", "HOUSING").andExpect(status().isBadRequest());
        open(me, "t:none", "HOUSING").andExpect(status().isNotFound());
        mvc.perform(get("/api/threads/abc").with(me)).andExpect(status().isNotFound());
        mvc.perform(get("/api/threads?cursor=abc").with(me)).andExpect(status().isBadRequest());
    }

    @Test
    void 로그인이나_CSRF가_없으면_막힘() throws Exception {
        mvc.perform(get("/api/threads")).andExpect(status().isUnauthorized());
        mvc.perform(post("/api/threads").with(me).contentType(MediaType.APPLICATION_JSON)
                .content("{\"itemId\":\"t:a1\",\"threadType\":\"HOUSING\"}")).andExpect(status().isForbidden());
    }
}
