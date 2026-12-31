package com.youth.backend.thread;

import com.jayway.jsonpath.JsonPath;
import com.sun.net.httpserver.HttpServer;
import com.youth.backend.user.User;
import com.youth.backend.user.UserRepository;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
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

import java.io.IOException;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.Executors;
import java.util.function.BooleanSupplier;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.csrf;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** 자리 찾기는 뒤에서 따로 돌아 되돌리기(@Transactional)가 안 된다. 만든 회원을 끝나고 지운다. AI는 부르지 않는다 */
@SpringBootTest(properties = {"ai.key=test-key", "thread.draft-timeout=3s"})
@AutoConfigureMockMvc
class ThreadSpotTest {
    static final String FORM = """
            {"notice":{},"criteria":[],"files":["김가상 신청서.hwpx","공고문.pdf"],"forms":[],"fields":[
              {"fieldId":"f1","form":"신청서","label":"성명","fillBy":"USER","common":"성명"},{"fieldId":"f3","form":"신청서","label":"지원동기","fillBy":"AI"}]}""";
    static final String SPOTS = "{\"spots\":[{\"fieldId\":\"f1\",\"file\":1,\"section\":0,\"paragraph\":3,\"start\":5,\"end\":17,\"was\":null}],\"usage\":{}}";
    static final String DRAFT = "{\"questions\":[],\"skippedFields\":[],\"sections\":[{\"fieldId\":\"f3\",\"text\":\"초안\"}],\"review\":[]}";
    static final List<String> asked = new CopyOnWriteArrayList<>();
    static volatile int code, slow;
    static final HttpServer python = fakePython();
    @TempDir static Path folder;

    @Autowired MockMvc mvc;
    @Autowired UserRepository users;
    @Autowired JdbcClient db;
    RequestPostProcessor me;
    long user, thread;

    @DynamicPropertySource
    static void settings(DynamicPropertyRegistry r) {
        r.add("ai.url", () -> "http://localhost:" + python.getAddress().getPort());
        r.add("thread.forms-dir", () -> folder.toString());
    }

    static HttpServer fakePython() {
        try {
            HttpServer s = HttpServer.create(new InetSocketAddress(InetAddress.getLoopbackAddress(), 0), 0);
            s.setExecutor(Executors.newCachedThreadPool(r -> Thread.ofPlatform().daemon().unstarted(r)));
            s.createContext("/internal/ai/", x -> {
                boolean spots = x.getRequestURI().getPath().endsWith("/forms/spots");
                String body = new String(x.getRequestBody().readAllBytes(), StandardCharsets.UTF_8);
                if (spots) {
                    asked.add(body);
                    try {
                        Thread.sleep(slow);
                    } catch (InterruptedException e) {
                        Thread.currentThread().interrupt();
                    }
                }
                byte[] out = (spots ? SPOTS : DRAFT).getBytes(StandardCharsets.UTF_8);
                x.getResponseHeaders().set("Content-Type", "application/json");
                x.sendResponseHeaders(spots ? code : 200, out.length);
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
    void 초안을_쓸_수_있는_스레드() throws Exception {
        asked.clear();
        code = 200;
        slow = 0;
        user = users.saveAndFlush(new User("spot-" + System.nanoTime() + "@example.com", "시험", "hash")).getUserId();
        me = ThreadAnswerTest.loggedIn(user);
        thread = db.sql("insert into thread (user_id, thread_type, title, status) values (?, 'HOUSING', '시험', 'OPEN') returning thread_id").param(user).query(Long.class).single();
        Path place = Files.createDirectories(folder.resolve(thread + "/a"));
        HwpxFillerUnitTest.zip(place.resolve("1.hwpx"), HwpxFillerUnitTest.SECTION);
        Files.writeString(place.resolve("2.pdf"), "PDF");
        form();
        db.sql("insert into thread_doc (thread_id, version, doc_type, content) values (?, 1, 'ANSWERS', ?)").params(thread, """
                {"asked":true,"common":{"성명":"김가상"},"values":{},"questions":[{"fieldId":"f3","question":"왜?","answer":"이사","more":false}]}""").update();
    }

    @AfterEach
    void 지우기() {
        db.sql("delete from thread_doc where thread_id in (select thread_id from thread where user_id = ?)").param(user).update();
        db.sql("delete from thread where user_id = ?").param(user).update();
        db.sql("delete from users where user_id = ?").param(user).update();
    }

    void form() {
        db.sql("insert into thread_doc (thread_id, version, doc_type, content, file_url) values (?, 1, 'FORM', ?, ?)").params(thread, FORM, thread + "/a").update();
    }

    long saved() {
        return db.sql("select count(*) from thread_doc where thread_id = ? and doc_type = 'SPOTS'").param(thread).query(Long.class).single();
    }

    static void until(BooleanSupplier ok) throws InterruptedException {
        for (int i = 0; i < 100 && !ok.getAsBoolean(); i++) Thread.sleep(50);
        assertThat(ok.getAsBoolean()).isTrue();
    }

    ResultActions send(String path) throws Exception {
        String at = JsonPath.read(mvc.perform(get("/api/threads/" + thread).with(me)).andReturn().getResponse().getContentAsString(), "$.updatedAt");
        return mvc.perform(post("/api/threads/" + thread + path).with(me).with(csrf()).contentType(MediaType.APPLICATION_JSON).content("{\"updatedAt\":\"" + at + "\"}"));
    }

    ResultActions files() throws Exception {
        return mvc.perform(get("/api/threads/" + thread + "/files").with(me)).andExpect(status().isOk());
    }

    @Test
    void 초안을_쓰는_동안_찾고_다시_쓰거나_받을_때는_찾지_않는다() throws Exception {
        send("/drafts").andExpect(status().isOk());
        until(() -> saved() == 1);
        send("/drafts").andExpect(status().isOk());
        send("/confirm").andExpect(status().isOk());
        files().andExpect(jsonPath("$.files[0].ready").value(true)).andExpect(jsonPath("$.files[0].filled").value(1));
        assertThat(asked).hasSize(1);
        // 파일은 번호로, 칸 목록은 한글이 깨지지 않게 보낸다. 적은 값과 올린 파일 이름, PDF는 보내지 않는다
        assertThat(asked.getFirst()).contains("1.hwpx", "\"label\":\"지원동기\"").doesNotContain("김가상", "이사", "2.pdf", "PDF");
    }

    @Test
    void 더_묻지_않고_바로_초안이_나와도_찾는다() throws Exception {
        db.sql("update thread_doc set content = replace(content, '\"asked\":true', '\"asked\":false') where thread_id = ? and doc_type = 'ANSWERS'").param(thread).update();
        send("/drafts").andExpect(status().isOk()).andExpect(jsonPath("$.draft.sections[0].text").value("초안"));
        until(() -> saved() == 1);
        assertThat(asked).hasSize(1);
    }

    @Test
    void 실패해도_초안과_승인은_되고_받을_때_다시_찾는다() throws Exception {
        code = 502;
        send("/drafts").andExpect(status().isOk()).andExpect(jsonPath("$.draft.sections[0].text").value("초안"));
        until(() -> !asked.isEmpty());
        files().andExpect(jsonPath("$.files[0].message").value("승인하면 양식에서 채울 자리를 찾아요."));
        send("/confirm").andExpect(status().isOk()).andExpect(jsonPath("$.status").value("DONE"));
        files().andExpect(jsonPath("$.files[0].message").value("채울 자리를 찾지 못했어요. 잠시 뒤 다시 시도해 주세요.")).andExpect(jsonPath("$.retry").value(true));
        assertThat(saved()).isZero();
        code = 200;
        files(); // 앞의 실패한 일이 끝나는 중이면 그것을 기다린다
        files().andExpect(jsonPath("$.files[0].ready").value(true));
    }

    @Test
    void 승인은_기다리지_않고_받기는_찾을_때까지_기다린다() throws Exception {
        slow = 1000;
        long start = System.nanoTime();
        send("/confirm").andExpect(status().isOk());
        assertThat(System.nanoTime() - start).isLessThan(900_000_000L);
        files().andExpect(jsonPath("$.files[0].ready").value(true));
        assertThat(asked).hasSize(1); // 승인할 때 시작한 것을 함께 기다린다
    }

    @Test
    void 찾는_사이에_양식이_바뀌면_버린다() throws Exception {
        slow = 700;
        send("/drafts").andExpect(status().isOk());
        until(() -> !asked.isEmpty());
        db.sql("delete from thread_doc where thread_id = ? and doc_type = 'FORM'").param(thread).update();
        form();
        Thread.sleep(1200);
        assertThat(saved()).isZero();
    }
}
