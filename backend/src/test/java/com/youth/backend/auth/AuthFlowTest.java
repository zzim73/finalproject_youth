package com.youth.backend.auth;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.http.MediaType;
import org.springframework.mock.web.MockHttpSession;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.transaction.annotation.Transactional;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.csrf;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.options;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** 진짜 DB에 가입→로그인→내 정보→로그아웃을 해 보고, 끝나면 되돌린다(@Transactional) */
@SpringBootTest
@AutoConfigureMockMvc
@Transactional
class AuthFlowTest {
    @Autowired MockMvc mvc;

    static final String SIGNUP = """
            {"email":"Flow-Test@Example.com","password":"Password123","nickname":"흐름"}""";

    @Test
    void 비밀번호는_4종류_중_3가지_이상() {
        for (String ok : new String[]{"Password123", "Password!!", "password1!", "PASSWORD1!", "Password1!", "Aa1" + "a".repeat(69)})
            assertTrue(ok.matches(AuthDtos.PASSWORD_RULE), ok);
        for (String bad : new String[]{"", "password", "password123", "PASSWORD!!", "12345678!", "Pass12!", "Pass word1", "Aa1" + "a".repeat(70)})
            assertFalse(bad.matches(AuthDtos.PASSWORD_RULE), bad);
    }

    @Test
    void 홈_화면에서_온_요청만_받아_줌() throws Exception {
        mvc.perform(options("/api/assistant/messages").header("Origin", "http://localhost:8000")
                        .header("Access-Control-Request-Method", "POST")
                        .header("Access-Control-Request-Headers", "content-type,x-xsrf-token"))
                .andExpect(status().isOk())
                .andExpect(header().string("Access-Control-Allow-Origin", "http://localhost:8000"))
                .andExpect(header().string("Access-Control-Allow-Credentials", "true"));
        mvc.perform(get("/api/me").header("Origin", "http://evil.example")).andExpect(status().isForbidden());
    }

    @Test
    void 가입_로그인_내정보_로그아웃() throws Exception {
        // 로그인 화면은 로그인 전에도 열림
        mvc.perform(get("/login.html")).andExpect(status().isOk());
        mvc.perform(get("/ai.gif")).andExpect(status().isOk());

        // 로그인 전에는 내 정보 못 봄
        mvc.perform(get("/api/me")).andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.code").value("LOGIN_REQUIRED"));

        // CSRF 헤더 없이 보내면 막힘
        mvc.perform(post("/api/auth/signup").contentType(MediaType.APPLICATION_JSON).content(SIGNUP))
                .andExpect(status().isForbidden()).andExpect(jsonPath("$.code").value("CSRF_FAILED"));

        // 가입 (이메일 대문자는 소문자로 정리돼서 저장)
        mvc.perform(post("/api/auth/signup").with(csrf()).contentType(MediaType.APPLICATION_JSON).content(SIGNUP))
                .andExpect(status().isCreated()).andExpect(jsonPath("$.nickname").value("흐름"))
                .andExpect(jsonPath("$.userId").isNumber());

        // 같은 이메일로 또 가입 → 409
        mvc.perform(post("/api/auth/signup").with(csrf()).contentType(MediaType.APPLICATION_JSON)
                        .content(SIGNUP.replace("Flow-Test", "flow-test")))
                .andExpect(status().isConflict()).andExpect(jsonPath("$.code").value("EMAIL_TAKEN"));

        // 이메일 형식 틀림 → 400, 그 칸의 안내문
        mvc.perform(post("/api/auth/signup").with(csrf()).contentType(MediaType.APPLICATION_JSON)
                        .content(SIGNUP.replace("Flow-Test@Example.com", "abc")))
                .andExpect(status().isBadRequest()).andExpect(jsonPath("$.message").value("이메일 형식이 아니에요."));

        // 비밀번호 규칙에 안 맞음 → 400 (한글 25자 이상은 예전에 500이 났음)
        for (String bad : new String[]{"password123", "Aa1!", "Aa1!" + "가".repeat(25)}) {
            mvc.perform(post("/api/auth/signup").with(csrf()).contentType(MediaType.APPLICATION_JSON)
                            .content(SIGNUP.replace("Password123", bad)))
                    .andExpect(status().isBadRequest()).andExpect(jsonPath("$.code").value("INVALID_INPUT"));
        }

        // 비밀번호 틀림 / 없는 이메일 → 둘 다 같은 오류
        for (String body : new String[]{
                "{\"email\":\"flow-test@example.com\",\"password\":\"wrong-pass\"}",
                "{\"email\":\"nobody@example.com\",\"password\":\"Password123\"}"}) {
            mvc.perform(post("/api/auth/login").with(csrf()).contentType(MediaType.APPLICATION_JSON).content(body))
                    .andExpect(status().isUnauthorized()).andExpect(jsonPath("$.code").value("LOGIN_FAILED"));
        }

        // 로그인 성공 → 세션(손목밴드)
        MockHttpSession session = (MockHttpSession) mvc.perform(post("/api/auth/login").with(csrf())
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"email\":\"FLOW-TEST@example.com\",\"password\":\"Password123\"}"))
                .andExpect(status().isOk()).andExpect(jsonPath("$.nickname").value("흐름"))
                .andReturn().getRequest().getSession(false);

        // 손목밴드로 내 정보 (비밀번호는 절대 안 나옴)
        mvc.perform(get("/api/me").session(session)).andExpect(status().isOk())
                .andExpect(jsonPath("$.email").value("flow-test@example.com"))
                .andExpect(jsonPath("$.hasProfile").value(false))
                .andExpect(jsonPath("$.passwordHash").doesNotExist())
                .andExpect(jsonPath("$.password").doesNotExist());

        // 로그아웃 → 204, 그 뒤엔 다시 401
        mvc.perform(post("/api/auth/logout").with(csrf()).session(session)).andExpect(status().isNoContent());
        mvc.perform(get("/api/me").session(session)).andExpect(status().isUnauthorized());
    }
}
