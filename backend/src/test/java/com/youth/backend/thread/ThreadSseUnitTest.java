package com.youth.backend.thread;

import com.sun.net.httpserver.HttpServer;
import com.youth.backend.common.ApiException;
import com.youth.backend.common.ErrorCode;
import jakarta.servlet.ServletOutputStream;
import jakarta.servlet.WriteListener;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.Test;
import org.springframework.mock.web.MockHttpServletResponse;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ObjectNode;

import java.io.IOException;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

/** DB 없이 실행하는 스레드 SSE 단위 시험: SlotBuffer, Writer, ThreadAiClient SSE 파싱 */
class ThreadSseUnitTest {
    static final JsonMapper JSON = JsonMapper.builder().build();
    static final HttpServer python = fakePython();
    static volatile String sseBody = "";
    static volatile int statusCode = 200;

    static HttpServer fakePython() {
        try {
            HttpServer s = HttpServer.create(new InetSocketAddress(InetAddress.getLoopbackAddress(), 0), 0);
            s.createContext("/internal/ai/", x -> {
                byte[] out = sseBody.getBytes(StandardCharsets.UTF_8);
                x.getResponseHeaders().set("Content-Type", statusCode == 200 ? "text/event-stream;charset=UTF-8" : "application/json");
                x.sendResponseHeaders(statusCode, out.length);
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

    @Test
    void 슬롯_버퍼는_조각난_자리를_모아_채우고_문항이_바뀌면_앞의_꼬리를_비운다() {
        var buf = new ThreadSse.SlotBuffer(Map.of("월세", "45만원", "성명", "홍길동"));
        var got = new ArrayList<ThreadSse.SlotBuffer.Chunk>();

        got.addAll(buf.feed("f1", 1, "매달 {월"));
        assertThat(got).extracting(ThreadSse.SlotBuffer.Chunk::text).containsExactly("매달 ");
        got.clear();

        got.addAll(buf.feed("f1", 1, "세} 내고 {성명} {미지}"));
        assertThat(got).extracting(ThreadSse.SlotBuffer.Chunk::text).containsExactly("45만원 내고 홍길동 [확인 필요: 미지]");
        got.clear();

        // 닫히지 않은 {가 있는 상태에서 다른 문항으로 전환되면 이전 문항의 보류 글자를 먼저 내보낸다
        got.addAll(buf.feed("f1", 1, "끝 {미완"));
        got.addAll(buf.feed("f2", 1, "둘째"));
        assertThat(got).extracting(c -> c.fieldId() + ":" + c.text())
                .containsExactly("f1:끝 ", "f1:{미완", "f2:둘째");

        // 닫히지 않은 {가 25자를 넘으면 일반 글자로 보고 바로 내보낸다
        got.clear();
        got.addAll(buf.feed("f2", 1, "{" + "가".repeat(30)));
        assertThat(got).hasSize(1);
        assertThat(got.get(0).text()).startsWith("{가가");
    }

    @Test
    void 화면이_닫혀도_Writer는_예외를_던지지_않고_사전_오류는_JSON으로_보낸다() throws Exception {
        // 1) SSE 열기 전 오류 → HTTP 상태코드 + JSON ErrorResponse
        var before = new MockHttpServletResponse();
        var w1 = new ThreadSse.Writer(before, JSON);
        w1.error(ErrorCode.VERSION_CONFLICT, ErrorCode.VERSION_CONFLICT.message);
        assertThat(before.getStatus()).isEqualTo(409);
        assertThat(before.getContentType()).startsWith("application/json");
        assertThat(before.getContentAsString()).contains("VERSION_CONFLICT");

        // 2) SSE 연 뒤 화면이 닫혀 IOException이 나도 예외를 삼키고 alive=false로 전환
        var broken = new MockHttpServletResponse() {
            @Override
            public ServletOutputStream getOutputStream() {
                return new ServletOutputStream() {
                    @Override public boolean isReady() { return true; }
                    @Override public void setWriteListener(WriteListener l) { }
                    @Override public void write(int b) throws IOException { throw new IOException("broken pipe"); }
                };
            }
        };
        var w2 = new ThreadSse.Writer(broken, JSON);
        w2.send("step", Map.of("stage", "write", "message", "쓰는 중"));
        assertThat(w2.isAlive()).isFalse();
        w2.send("done", Map.of("ok", true)); // 이후 호출도 예외 없이 무시
    }

    @Test
    void ThreadAiClient는_SSE_이벤트를_전달하고_result와_error를_처리한다() {
        var client = new ThreadAiClient("http://localhost:" + python.getAddress().getPort(), "k",
                Duration.ofSeconds(2), Duration.ofSeconds(2), JSON);
        statusCode = 200;
        sseBody = """
                event: step
                data: {"stage":"write","message":"초안을 쓰고 있어요"}

                event: draft.delta
                data: {"fieldId":"f1","text":"안녕","pass":1}

                event: result
                data: {"questions":[],"sections":[{"fieldId":"f1","text":"안녕"}],"review":[],"skippedFields":[]}

                """;
        var events = new ArrayList<String>();
        ObjectNode out = client.draftStream(JSON.createObjectNode(), (name, data) -> events.add(name + ":" + data.path("stage").asString(data.path("text").asString(""))));
        assertThat(events).containsExactly("step:write", "draft.delta:안녕");
        assertThat(out.path("sections").get(0).path("text").asString()).isEqualTo("안녕");

        // Python이 error 이벤트를 보내면 매칭되는 ApiException으로 변환
        sseBody = """
                event: step
                data: {"stage":"extract","message":"읽는 중"}

                event: error
                data: {"code":"UNSUPPORTED_FILE","message":"암호가 걸린 파일이에요."}

                """;
        assertThatThrownBy(() -> client.parseFormsStream(List.of(new ThreadAiClient.Upload("a.hwp", new byte[]{1})), (n, d) -> {}))
                .isInstanceOf(ApiException.class)
                .hasMessage("암호가 걸린 파일이에요.");
    }
}
