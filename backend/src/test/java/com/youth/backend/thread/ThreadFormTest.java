package com.youth.backend.thread;

import com.jayway.jsonpath.JsonPath;
import com.sun.net.httpserver.HttpServer;
import com.youth.backend.user.User;
import com.youth.backend.user.UserRepository;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.mock.web.MockMultipartFile;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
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
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;
import java.util.List;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.authentication;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.csrf;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.multipart;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** 진짜 Python 대신 흉내 내는 서버로 양식 올리기를 본다. AI는 부르지 않고, DB는 끝나면 되돌린다 */
@SpringBootTest(properties = {"ai.key=test-key", "thread.form-timeout=2s"})
@AutoConfigureMockMvc
@Transactional
class ThreadFormTest {
    static final String FORM = """
            {"notice":{"title":"공고"},"documents":[],"forms":[],"fields":[{"fieldId":"f1","label":"성명"}],"criteria":[],"skipped":[]}""";
    static final HttpServer python = fakePython();
    static volatile String reply, gotKey, gotBody;
    static volatile int code;
    static volatile CountDownLatch arrived, release;
    @TempDir static Path folder;

    @Autowired MockMvc mvc;
    @Autowired UserRepository users;
    @Autowired JdbcClient db;
    @Autowired ThreadFormService forms;
    RequestPostProcessor me, other;
    int thread;

    @DynamicPropertySource
    static void settings(DynamicPropertyRegistry r) {
        r.add("ai.url", () -> "http://localhost:" + python.getAddress().getPort());
        r.add("thread.forms-dir", () -> folder.toString());
    }

    static HttpServer fakePython() {
        try {
            HttpServer s = HttpServer.create(new InetSocketAddress(InetAddress.getLoopbackAddress(), 0), 0);
            s.setExecutor(Executors.newCachedThreadPool(r -> { Thread t = new Thread(r); t.setDaemon(true); return t; }));
            s.createContext("/internal/ai/forms/parse", x -> {
                gotKey = x.getRequestHeaders().getFirst("X-Internal-Key");
                gotBody = new String(x.getRequestBody().readAllBytes(), StandardCharsets.UTF_8);
                arrived.countDown();
                try { release.await(10, TimeUnit.SECONDS); } catch (InterruptedException ignored) { }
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
    void 스레드_하나() throws Exception {
        reply = FORM;
        code = 200;
        gotBody = null;
        arrived = new CountDownLatch(1);
        release = new CountDownLatch(0); // 바로 답한다
        me = loggedIn("form-me@example.com");
        other = loggedIn("form-other@example.com");
        db.sql("insert into item (item_id, source, category, title) values ('t:f1', 'housing_sale', '시험', '분양 공고')").update();
        String body = mvc.perform(post("/api/threads").with(me).with(csrf()).contentType(MediaType.APPLICATION_JSON)
                .content("{\"itemId\":\"t:f1\",\"threadType\":\"HOUSING\"}")).andExpect(status().isCreated())
                .andReturn().getResponse().getContentAsString();
        thread = JsonPath.read(body, "$.threadId");
    }

    RequestPostProcessor loggedIn(String email) {
        Long id = users.saveAndFlush(new User(email, "시험", "hash")).getUserId();
        return authentication(UsernamePasswordAuthenticationToken.authenticated(id, null, List.of()));
    }

    static MockMultipartFile file(String name) {
        return new MockMultipartFile("files", name, null, "양식".getBytes(StandardCharsets.UTF_8));
    }

    ResultActions upload(RequestPostProcessor who, MockMultipartFile... files) throws Exception {
        var request = multipart("/api/threads/" + thread + "/form");
        for (var f : files) request.file(f);
        return mvc.perform(request.with(who).with(csrf()));
    }

    ResultActions detail() throws Exception {
        return mvc.perform(get("/api/threads/" + thread).with(me)).andExpect(status().isOk());
    }

    @Test
    void 올리면_읽은_결과가_저장된다() throws Exception {
        detail().andExpect(jsonPath("$.form").isEmpty());
        upload(me, file("../신청서.hwp"), file("공고문.PDF")).andExpect(status().isOk())
                .andExpect(jsonPath("$.fields[0].label").value("성명"));
        detail().andExpect(jsonPath("$.form.fields[0].fieldId").value("f1"))
                .andExpect(jsonPath("$.form.files.length()").value(2));

        assertThat(gotKey).isEqualTo("test-key");
        assertThat(gotBody).contains("name=\"files\"");
        String place = db.sql("select file_url from thread_doc where thread_id = ?").param(thread).query(String.class).single();
        try (var kept = Files.list(folder.resolve(place))) { // 올린 이름은 경로로 쓰지 않는다
            assertThat(kept.map(p -> p.getFileName().toString())).containsExactlyInAnyOrder("1.hwp", "1.hwp.failed", "2.pdf"); // 가짜 HWP라 변환 실패 표시가 남는다
        }
    }

    @Test
    void HWP는_HWPX도_함께_보관하고_Python에는_원본만_보낸다() throws Exception {
        Path hwp = folder.resolve("sample.hwp");
        HwpConverterUnitTest.sample(hwp);
        upload(me, file("공고문.pdf"), new MockMultipartFile("files", "신청서.HWP", null, Files.readAllBytes(hwp))).andExpect(status().isOk())
                .andExpect(jsonPath("$.files.length()").value(2));

        String place = db.sql("select file_url from thread_doc where thread_id = ?").param(thread).query(String.class).single();
        try (var kept = Files.list(folder.resolve(place))) {
            assertThat(kept.map(p -> p.getFileName().toString())).containsExactlyInAnyOrder("1.pdf", "2.hwp", "2.hwpx");
        }
        assertThat(gotBody.split("name=\"files\"", -1)).hasSize(3); // 올린 파일 두 개뿐
    }

    @Test
    void 다시_올리면_예전_결과와_답과_초안을_비운다() throws Exception {
        upload(me, file("a.hwp")).andExpect(status().isOk());
        db.sql("insert into thread_doc (thread_id, version, doc_type, content) values (?, 1, 'ANSWERS', '{}'), (?, 1, 'DRAFT', '{}'), (?, 1, 'SPOTS', '{}')").params(thread, thread, thread).update();

        code = 502; // 읽기에 실패하면 예전 것을 그대로 둔다
        upload(me, file("b.hwp")).andExpect(status().isBadGateway());
        assertThat(types()).containsExactlyInAnyOrder("FORM", "ANSWERS", "DRAFT", "SPOTS");

        code = 200;
        reply = FORM.replace("성명", "이름");
        upload(me, file("b.hwp")).andExpect(status().isOk());
        assertThat(types()).containsExactly("FORM");
        detail().andExpect(jsonPath("$.form.fields[0].label").value("이름"));
    }

    List<String> types() {
        return db.sql("select doc_type from thread_doc where thread_id = ?").param(thread).query(String.class).list();
    }

    @Test
    void 잘못된_파일과_남의_스레드는_Python까지_안_감() throws Exception {
        upload(other, file("a.hwp")).andExpect(status().isNotFound());
        upload(me).andExpect(status().isBadRequest());
        upload(me, file("a.docx")).andExpect(status().isUnsupportedMediaType()).andExpect(jsonPath("$.code").value("UNSUPPORTED_FILE"));
        upload(me, file("pdf")).andExpect(status().isUnsupportedMediaType()).andExpect(jsonPath("$.code").value("UNSUPPORTED_FILE"));
        upload(me, new MockMultipartFile("files", "a.hwp", null, new byte[0])).andExpect(status().isBadRequest());
        var many = new MockMultipartFile[11];
        Arrays.setAll(many, i -> file(i + ".hwp"));
        upload(me, many).andExpect(status().isBadRequest());
        assertThat(gotBody).isNull();
    }

    @Test
    void Python의_안내를_보여_주고_느리거나_이상하면_약속된_오류() throws Exception {
        code = 415;
        reply = "{\"detail\":{\"code\":\"UNSUPPORTED_FILE\",\"message\":\"암호가 걸린 파일이에요.\"}}";
        upload(me, file("a.hwp")).andExpect(status().isUnsupportedMediaType()).andExpect(jsonPath("$.message").value("암호가 걸린 파일이에요."));
        code = 500;
        reply = "고장";
        upload(me, file("a.hwp")).andExpect(status().isBadGateway()).andExpect(jsonPath("$.code").value("AI_FAILED"));
        code = 200;
        upload(me, file("a.hwp")).andExpect(status().isBadGateway());
        release = new CountDownLatch(1);
        upload(me, file("a.hwp")).andExpect(status().isGatewayTimeout()).andExpect(jsonPath("$.code").value("AI_TIMEOUT"));
        release.countDown();
        assertThat(types()).isEmpty();
    }

    @Test
    void 읽는_중에_또_올리면_막는다() throws Exception {
        release = new CountDownLatch(1);
        long id = thread;
        // Python에 요청이 닿으면 '읽는 중' 표시가 있는지 보고, 그다음 답하게 한다
        var seen = CompletableFuture.supplyAsync(() -> {
            try {
                return arrived.await(1, TimeUnit.SECONDS) && forms.running.contains(id);
            } catch (InterruptedException e) {
                return false;
            } finally {
                release.countDown();
            }
        });
        upload(me, file("a.hwp")).andExpect(status().isOk());
        assertThat(seen.get(5, TimeUnit.SECONDS)).isTrue(); // 읽는 동안 표시가 있고
        assertThat(forms.running).isEmpty();                // 끝나면 지워진다

        forms.running.add(id);
        try {
            upload(me, file("a.hwp")).andExpect(status().isConflict()).andExpect(jsonPath("$.code").value("ALREADY_RUNNING"));
        } finally {
            forms.running.remove(id);
        }
    }
}
