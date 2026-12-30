package com.youth.backend.thread;

import com.jayway.jsonpath.JsonPath;
import com.sun.net.httpserver.HttpServer;
import com.youth.backend.user.User;
import com.youth.backend.user.UserRepository;
import jakarta.persistence.EntityManager;
import jakarta.servlet.ServletOutputStream;
import jakarta.servlet.WriteListener;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.mock.web.MockHttpServletResponse;
import org.springframework.mock.web.MockMultipartFile;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.request.RequestPostProcessor;
import org.springframework.transaction.annotation.Transactional;

import java.io.IOException;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.csrf;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.multipart;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** 스레드 SSE 통합 시험 (가짜 Python + 로컬 DB). 창이 닫혀도 저장되는지와 Accept 분기·사전 검증을 확인한다 */
@SpringBootTest(properties = {"ai.key=test-key", "thread.form-timeout=2s", "thread.draft-timeout=2s"})
@AutoConfigureMockMvc
@Transactional
class ThreadStreamTest {
    static final HttpServer python = fakePython();
    static volatile String reply;
    static volatile int code;
    @TempDir static Path folder;

    @Autowired MockMvc mvc;
    @Autowired UserRepository users;
    @Autowired JdbcClient db;
    @Autowired EntityManager em;
    @Autowired ThreadFormService forms;
    @Autowired ThreadDraftService drafts;
    RequestPostProcessor me;
    Long userId;
    long thread;

    @DynamicPropertySource
    static void settings(DynamicPropertyRegistry r) {
        r.add("ai.url", () -> "http://localhost:" + python.getAddress().getPort());
        r.add("thread.forms-dir", () -> folder.toString());
    }

    static HttpServer fakePython() {
        try {
            HttpServer s = HttpServer.create(new InetSocketAddress(InetAddress.getLoopbackAddress(), 0), 0);
            s.createContext("/internal/ai/", x -> {
                byte[] out = reply.getBytes(StandardCharsets.UTF_8);
                x.getResponseHeaders().set("Content-Type", x.getRequestURI().getPath().endsWith("/stream") ? "text/event-stream;charset=UTF-8" : "application/json");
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
    void 준비() {
        code = 200;
        userId = users.saveAndFlush(new User("sse-me@example.com", "시험", "hash")).getUserId();
        me = ThreadAnswerTest.loggedIn(userId);
        thread = db.sql("insert into thread (user_id, thread_type, title, status) values (?, 'HOUSING', 'SSE 시험', 'OPEN') returning thread_id")
                .param(userId).query(Long.class).single();
    }

    void fresh() {
        em.flush();
        em.clear();
    }

    String detail() throws Exception {
        fresh();
        return mvc.perform(get("/api/threads/" + thread).with(me)).andExpect(status().isOk()).andReturn().getResponse().getContentAsString();
    }

    @Test
    void 양식_읽기_SSE는_단계를_보내고_DB에_저장하며_사전_오류는_JSON으로_막는다() throws Exception {
        // 1) Accept: text/event-stream 단독 요청에서도 사전 검증 실패 시 406이 아니라 415 JSON
        mvc.perform(multipart("/api/threads/" + thread + "/form")
                        .file(new MockMultipartFile("files", "a.docx", null, "x".getBytes(StandardCharsets.UTF_8)))
                        .accept(MediaType.TEXT_EVENT_STREAM).with(me).with(csrf()))
                .andExpect(status().isUnsupportedMediaType())
                .andExpect(jsonPath("$.code").value("UNSUPPORTED_FILE"));

        // 2) 정상 스트림: step → save → done + DB 저장
        reply = """
                event: step
                data: {"stage":"extract","message":"파일에서 글자를 꺼내고 있어요 (1/1)"}

                event: result
                data: {"notice":{"title":"공고"},"documents":[],"forms":[],"fields":[{"fieldId":"f1","label":"성명"}],"criteria":[],"skipped":[]}

                """;
        String body = mvc.perform(multipart("/api/threads/" + thread + "/form")
                        .file(new MockMultipartFile("files", "신청서.hwp", null, "양식".getBytes(StandardCharsets.UTF_8)))
                        .accept(MediaType.TEXT_EVENT_STREAM).with(me).with(csrf()))
                .andExpect(status().isOk())
                .andReturn().getResponse().getContentAsString();

        assertThat(body).contains("event: step", "파일에서 글자를 꺼내고 있어요", "결과를 저장하고 있어요", "event: done");
        assertThat((String) JsonPath.read(detail(), "$.form.fields[0].label")).isEqualTo("성명");
        assertThat(forms.running).isEmpty();
    }

    @Test
    void 양식_읽기_SSE는_원본만_보관한_뒤_변환_전에_단계를_알린다() throws Exception {
        reply = """
                event: step
                data: {"stage":"extract","message":"읽는 중"}

                event: result
                data: {"fields":[]}

                """;
        Path hwp = folder.resolve("sample.hwp");
        HwpConverterUnitTest.sample(hwp);
        List<List<String>> kept = new ArrayList<>(); // 화면으로 내보낼 때마다 보관 폴더에 있던 파일
        var screen = new MockHttpServletResponse() {
            @Override
            public ServletOutputStream getOutputStream() {
                var out = super.getOutputStream();
                return new ServletOutputStream() {
                    @Override public boolean isReady() { return true; }
                    @Override public void setWriteListener(WriteListener l) { }
                    @Override public void write(int b) throws IOException { out.write(b); }
                    @Override public void flush() throws IOException {
                        out.flush();
                        try (var files = Files.walk(folder.resolve(String.valueOf(thread)))) {
                            kept.add(files.filter(Files::isRegularFile).map(f -> f.getFileName().toString()).sorted().toList());
                        }
                    }
                };
            }
        };
        forms.uploadStream(userId, thread, List.of(new MockMultipartFile("files", "신청서.hwp", null, Files.readAllBytes(hwp))), screen);

        assertThat(screen.getContentAsString()).startsWith("event: step").containsSubsequence(
                "\"stage\":\"convert\"", "\"stage\":\"extract\"", "\"stage\":\"save\"", "event: done");
        assertThat(kept.get(0)).containsExactly("1.hwp");           // convert 단계를 보낸 때는 아직 바꾸기 전
        assertThat(kept.get(1)).containsExactly("1.hwp", "1.hwpx"); // Python이 읽기 시작할 때는 바꾼 뒤
    }

    @Test
    void 초안_SSE는_슬롯을_채워_스트리밍하고_화면이_닫혀도_DB에_저장한다() throws Exception {
        db.sql("insert into thread_doc (thread_id, version, doc_type, content) values (?, 1, 'FORM', ?)")
                .params(thread, ThreadDraftTest.FORM).update();
        String at = JsonPath.read(detail(), "$.updatedAt");
        fresh();
        mvc.perform(put("/api/threads/" + thread + "/answers").with(me).with(csrf()).contentType(MediaType.APPLICATION_JSON)
                .content("{\"updatedAt\":\"%s\",\"applicantType\":\"청년\",\"common\":{\"성명\":\"홍길동\"},\"values\":{\"f2\":\"45만원\"}}".formatted(at)))
                .andExpect(status().isOk());
        reply = ThreadDraftTest.QUESTIONS;
        at = JsonPath.read(detail(), "$.updatedAt");
        fresh();
        mvc.perform(post("/api/threads/" + thread + "/questions").with(me).with(csrf()).contentType(MediaType.APPLICATION_JSON)
                .content("{\"updatedAt\":\"%s\"}".formatted(at))).andExpect(status().isOk());
        at = JsonPath.read(detail(), "$.updatedAt");
        fresh();
        mvc.perform(put("/api/threads/" + thread + "/answers").with(me).with(csrf()).contentType(MediaType.APPLICATION_JSON)
                .content("{\"updatedAt\":\"%s\",\"applicantType\":\"청년\",\"common\":{\"성명\":\"홍길동\"},\"values\":{\"f2\":\"45만원\"},\"replies\":[\"월세가 부담됩니다\"]}".formatted(at)))
                .andExpect(status().isOk());

        // 1) 정상 스트리밍: 조각난 {월 + 세}가 45만원으로 치환돼 나가고 done으로 DB 저장
        reply = """
                event: step
                data: {"stage":"write","message":"초안을 쓰고 있어요"}

                event: draft.delta
                data: {"fieldId":"f3","text":"매달 {월","pass":1}

                event: draft.delta
                data: {"fieldId":"f3","text":"세} 내는 {성명}","pass":1}

                event: result
                data: {"questions":[],"skippedFields":[],"sections":[{"fieldId":"f3","text":"매달 {월세}을 내는 {성명}"}],"review":[]}

                """;
        at = JsonPath.read(detail(), "$.updatedAt");
        fresh();
        String sse = mvc.perform(post("/api/threads/" + thread + "/drafts")
                        .accept(MediaType.TEXT_EVENT_STREAM).with(me).with(csrf()).contentType(MediaType.APPLICATION_JSON)
                        .content("{\"updatedAt\":\"%s\"}".formatted(at)))
                .andExpect(status().isOk())
                .andReturn().getResponse().getContentAsString();
        String beforeDone = sse.substring(0, sse.indexOf("event: done"));
        assertThat(beforeDone).contains("event: draft.delta", "45만원 내는 홍길동").doesNotContain("{월세}", "{성명}");
        assertThat(sse).contains("event: done", "매달 45만원을 내는 홍길동");
        assertThat((Integer) JsonPath.read(detail(), "$.drafts[0].version")).isEqualTo(1);

        // 2) 화면이 중간에 닫혀 IOException이 터져도 Python 결과를 끝까지 받아 버전 2로 DB 저장
        var closedScreen = new MockHttpServletResponse() {
            @Override
            public ServletOutputStream getOutputStream() {
                return new ServletOutputStream() {
                    @Override public boolean isReady() { return true; }
                    @Override public void setWriteListener(WriteListener l) { }
                    @Override public void write(int b) throws IOException { throw new IOException("client closed"); }
                };
            }
        };
        at = JsonPath.read(detail(), "$.updatedAt");
        fresh();
        drafts.draftStream(userId, thread, new ThreadDtos.WriteRequest(OffsetDateTime.parse(at), null, null, null), closedScreen);
        assertThat((List<Integer>) JsonPath.read(detail(), "$.drafts[*].version")).containsExactly(2, 1);
        assertThat(forms.running).isEmpty();
    }
}
