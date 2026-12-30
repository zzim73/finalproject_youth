package com.youth.backend.thread;

import com.youth.backend.common.ErrorCode;
import com.youth.backend.common.GlobalExceptionHandler;
import jakarta.servlet.http.HttpServletResponse;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.MediaType;
import tools.jackson.databind.json.JsonMapper;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.Map;

/** 스레드 SSE 도우미: 화면이 닫혀도 저장까지 마치게 하는 출력기(Writer)와 스트리밍 중 {월세} 자리를 채우는 버퍼(SlotBuffer) */
class ThreadSse {
    private static final Logger log = LoggerFactory.getLogger(ThreadSse.class);

    static class Writer {
        private final HttpServletResponse screen;
        private final JsonMapper json;
        private boolean started;
        private boolean alive = true;

        Writer(HttpServletResponse screen, JsonMapper json) {
            this.screen = screen;
            this.json = json;
        }

        void start() {
            if (started || !alive) return;
            started = true;
            screen.setStatus(HttpServletResponse.SC_OK);
            screen.setContentType("text/event-stream;charset=UTF-8");
            screen.setHeader("Cache-Control", "no-cache");
            screen.setHeader("X-Accel-Buffering", "no");
        }

        /** 화면이 먼저 닫혀도 예외를 밖으로 던지지 않는다: Spring이 Python 결과를 끝까지 받아 DB에 저장해야 한다 */
        void send(String event, Object payload) {
            if (!alive) return;
            start();
            try {
                String block = "event: " + event + "\ndata: " + json.writeValueAsString(payload) + "\n\n";
                screen.getOutputStream().write(block.getBytes(StandardCharsets.UTF_8));
                screen.getOutputStream().flush();
            } catch (IOException gone) {
                alive = false;
                log.info("스레드 SSE 화면이 먼저 닫힘");
            }
        }

        /** SSE를 열기 전 오류는 JSON 상태코드로(Accept: text/event-stream 단독 요청의 406도 막음), 연 뒤에는 error 이벤트로 보낸다 */
        void error(ErrorCode code, String message) {
            if (!started && !screen.isCommitted()) {
                try {
                    screen.setStatus(code.status.value());
                    screen.setContentType(MediaType.APPLICATION_JSON_VALUE);
                    screen.setCharacterEncoding(StandardCharsets.UTF_8.name());
                    json.writeValue(screen.getOutputStream(), GlobalExceptionHandler.body(code, message));
                    screen.flushBuffer();
                } catch (IOException gone) {
                    alive = false;
                }
                return;
            }
            send("error", GlobalExceptionHandler.body(code, message));
        }

        boolean isAlive() {
            return alive;
        }
    }

    /**
     * 스트리밍 조각 경계에서 {월 + 세}처럼 잘린 자리를 잠깐 모았다가 실제 값으로 채워 내보낸다.
     * 닫히지 않은 {가 길어지거나 줄이 바뀌면 자리가 아닌 일반 글자로 보고 바로 내보낸다
     */
    static class SlotBuffer {
        private static final int MAX_HOLD = 25;
        private final Map<String, String> slots;
        private final StringBuilder pending = new StringBuilder();
        private String fieldId;
        private int pass;

        SlotBuffer(Map<String, String> slots) {
            this.slots = slots;
        }

        record Chunk(String fieldId, int pass, String text) {
        }

        /** 들어온 조각을 치환해 바로 보낼 수 있는 만큼 돌려준다. 문항이나 pass가 바뀌면 앞의 보류 글자도 먼저 내보낸다 */
        java.util.List<Chunk> feed(String nextField, int nextPass, String text) {
            if (text == null || text.isEmpty()) return java.util.List.of();
            var out = new java.util.ArrayList<Chunk>(2);
            if (fieldId != null && (!nextField.equals(fieldId) || nextPass != pass)) {
                Chunk prev = flush();
                if (prev != null) out.add(prev);
            }
            fieldId = nextField;
            pass = nextPass;
            pending.append(text);
            String ready = take(false);
            if (!ready.isEmpty()) out.add(new Chunk(fieldId, pass, ready));
            return out;
        }

        /** 단계가 바뀌거나 스트림이 끝날 때 남은 보류 글자를 모두 내보낸다 */
        Chunk flush() {
            if (pending.isEmpty() || fieldId == null) return null;
            String ready = take(true);
            return ready.isEmpty() ? null : new Chunk(fieldId, pass, ready);
        }

        private String take(boolean all) {
            String buf = pending.toString();
            int open = buf.lastIndexOf('{');
            int close = open >= 0 ? buf.indexOf('}', open) : -1;
            // 닫히지 않은 {가 끝에 있고 아직 슬롯 길이 범위면 그 앞까지만 보낸다
            if (!all && open >= 0 && close < 0) {
                String tail = buf.substring(open);
                if (tail.length() <= MAX_HOLD && tail.indexOf('\n') < 0) {
                    String head = buf.substring(0, open);
                    pending.setLength(0);
                    pending.append(tail);
                    return head.isEmpty() ? "" : ThreadDraftService.fill(head, slots);
                }
            }
            pending.setLength(0);
            return ThreadDraftService.fill(buf, slots);
        }
    }
}
