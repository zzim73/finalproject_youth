package com.youth.backend.chat;

import jakarta.servlet.http.HttpServletResponse;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import tools.jackson.databind.json.JsonMapper;

import java.io.IOException;
import java.nio.charset.StandardCharsets;

/** 화면으로 진행 단계와 답을 차례로 보낸다(SSE). 화면이 먼저 닫혀도 예외를 내지 않아, 다시 찾아갈 답을 끝까지 만든다 */
class ChatStream {
    private static final Logger log = LoggerFactory.getLogger(ChatStream.class);
    private final HttpServletResponse screen;
    private final JsonMapper json;
    private boolean started;
    private boolean closed;

    ChatStream(HttpServletResponse screen, JsonMapper json) {
        this.screen = screen;
        this.json = json;
    }

    boolean started() {
        return started;
    }

    void send(String event, Object data) {
        if (closed) return;
        if (!started) {
            started = true;
            screen.setContentType("text/event-stream;charset=UTF-8");
            screen.setHeader("Cache-Control", "no-cache");
            screen.setHeader("X-Accel-Buffering", "no"); // 중간 서버가 모았다가 한꺼번에 보내지 않게
        }
        try {
            screen.getOutputStream().write(("event: " + event + "\ndata: " + json.writeValueAsString(data) + "\n\n").getBytes(StandardCharsets.UTF_8));
            screen.getOutputStream().flush();
        } catch (IOException gone) {
            closed = true;
            log.info("채팅 화면이 먼저 닫힘");
        }
    }
}
