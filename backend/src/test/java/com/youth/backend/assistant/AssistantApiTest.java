package com.youth.backend.assistant;

import com.sun.net.httpserver.HttpServer;
import com.youth.backend.user.User;
import com.youth.backend.user.UserRepository;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.http.MediaType;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;
import org.springframework.test.web.servlet.request.RequestPostProcessor;
import org.springframework.transaction.annotation.Transactional;

import java.io.IOException;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.util.List;
import java.util.concurrent.Executors;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.authentication;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.csrf;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** 진짜 Python 대신 흉내 내는 작은 서버를 띄워, 잘 될 때·고장 났을 때·느릴 때를 본다 */
@SpringBootTest(properties = {"ai.key=test-key", "ai.timeout=1s"})
@AutoConfigureMockMvc
@Transactional
class AssistantApiTest {
    static final HttpServer python = fakePython();
    static volatile String mode, gotKey, gotBody;

    @Autowired MockMvc mvc;
    @Autowired UserRepository users;
    RequestPostProcessor me;

    @DynamicPropertySource
    static void aiUrl(DynamicPropertyRegistry r) {
        r.add("ai.url", () -> "http://localhost:" + python.getAddress().getPort());
    }

    static HttpServer fakePython() {
        try {
            HttpServer s = HttpServer.create(new InetSocketAddress(InetAddress.getLoopbackAddress(), 0), 0);
            s.setExecutor(Executors.newCachedThreadPool(r -> { Thread t = new Thread(r); t.setDaemon(true); return t; }));
            s.createContext("/internal/ai/assistant", x -> {
                gotKey = x.getRequestHeaders().getFirst("X-Internal-Key");
                gotBody = new String(x.getRequestBody().readAllBytes(), "UTF-8");
                if ("느림".equals(mode)) try { Thread.sleep(2500); } catch (InterruptedException ignored) { }
                byte[] out = "{\"reply\":\"반가워요\"}".getBytes("UTF-8");
                x.getResponseHeaders().set("Content-Type", "application/json");
                x.sendResponseHeaders("고장".equals(mode) ? 500 : 200, out.length);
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
    void 회원() {
        mode = "정상";
        gotBody = null;
        Long id = users.saveAndFlush(new User("assistant-me@example.com", "시험이름", "hash")).getUserId();
        me = authentication(UsernamePasswordAuthenticationToken.authenticated(id, null, List.of()));
    }

    ResultActions send(MockHttpServletRequestBuilder to, String body) throws Exception {
        return mvc.perform(to.with(me).with(csrf()).contentType(MediaType.APPLICATION_JSON).content(body));
    }

    ResultActions talk(String body) throws Exception {
        return send(post("/api/assistant/messages"), body);
    }

    @Test
    void 말과_프로필을_넘기고_답을_받음() throws Exception {
        send(put("/api/me/profile"), "{\"regionSido\":\"서울\",\"regionGu\":\"마포구\"}").andExpect(status().isOk());
        talk("{\"message\":\"안녕\"}").andExpect(status().isOk()).andExpect(jsonPath("$.reply").value("반가워요"));

        assertThat(gotKey).isEqualTo("test-key");
        assertThat(gotBody).contains("안녕", "마포구").doesNotContain("시험이름", "assistant-me@example.com");
    }

    @Test
    void Python이_고장나거나_느리면_약속된_오류() throws Exception {
        mode = "고장";
        talk("{\"message\":\"안녕\"}").andExpect(status().isBadGateway()).andExpect(jsonPath("$.code").value("AI_FAILED"));
        mode = "느림";
        talk("{\"message\":\"안녕\"}").andExpect(status().isGatewayTimeout()).andExpect(jsonPath("$.code").value("AI_TIMEOUT"));
    }

    @Test
    void 빈_말이나_로그인_안_한_사람은_Python까지_안_감() throws Exception {
        talk("{\"message\":\" \"}").andExpect(status().isBadRequest());
        mvc.perform(post("/api/assistant/messages").with(csrf()).contentType(MediaType.APPLICATION_JSON).content("{\"message\":\"안녕\"}"))
                .andExpect(status().isUnauthorized());
        assertThat(gotBody).isNull();
    }
}
