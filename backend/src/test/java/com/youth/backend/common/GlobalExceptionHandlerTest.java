package com.youth.backend.common;

import org.junit.jupiter.api.Test;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

class GlobalExceptionHandlerTest {

    @RestController
    static class Fake {
        @GetMapping("/fail") void fail() { throw new ApiException(ErrorCode.LOGIN_FAILED); }
        @GetMapping("/boom") void boom() { throw new IllegalStateException("비밀 속 내용"); }
    }

    MockMvc mvc = MockMvcBuilders.standaloneSetup(new Fake())
            .setControllerAdvice(new GlobalExceptionHandler()).build();

    @Test
    void 약속한_오류는_code_message_requestId로_답한다() throws Exception {
        mvc.perform(get("/fail"))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.code").value("LOGIN_FAILED"))
                .andExpect(jsonPath("$.message").value("이메일이나 비밀번호가 맞지 않아요."))
                .andExpect(jsonPath("$.requestId").isNotEmpty());
    }

    @Test
    void 모르는_오류는_속_내용을_숨기고_500() throws Exception {
        mvc.perform(get("/boom"))
                .andExpect(status().isInternalServerError())
                .andExpect(jsonPath("$.code").value("INTERNAL_ERROR"))
                .andExpect(jsonPath("$.message").value("서버 오류가 났어요."));
    }
}
