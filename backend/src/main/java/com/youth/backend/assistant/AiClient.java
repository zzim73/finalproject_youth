package com.youth.backend.assistant;

import com.youth.backend.assistant.AssistantDtos.AiRequest;
import com.youth.backend.common.ApiException;
import com.youth.backend.common.ErrorCode;
import com.youth.backend.common.GlobalExceptionHandler;
import jakarta.servlet.http.HttpServletResponse;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;
import tools.jackson.databind.json.JsonMapper;

import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.SocketTimeoutException;
import java.nio.charset.StandardCharsets;
import java.time.Duration;

/** Python에 전화하는 심부름꾼 (Repository가 DB에 다녀오듯, 얘는 Python AI 서버에 다녀온다) */
@Component
public class AiClient {
    private static final Logger log = LoggerFactory.getLogger(AiClient.class);
    private final RestClient python;
    private final JsonMapper json;

    public AiClient(@Value("${ai.url}") String url, @Value("${ai.key}") String key, @Value("${ai.timeout}") Duration timeout, JsonMapper json) {
        var http = new SimpleClientHttpRequestFactory();
        http.setConnectTimeout(Duration.ofSeconds(3)); // 꺼져 있으면 빨리 포기
        http.setReadTimeout(timeout);                  // 소식 하나를 기다리는 시간. 새 소식이 오면 처음부터 다시 잰다
        this.python = RestClient.builder().requestFactory(http).baseUrl(url).defaultHeader("X-Internal-Key", key).build();
        this.json = json;
    }

    /** Python이 보내는 소식(SSE)을 모으지 않고 오는 대로 화면에 넘긴다 */
    void assistant(AiRequest request, HttpServletResponse screen) {
        try {
            python.post().uri("/internal/ai/assistant").body(request).exchange((req, res) -> {
                if (!res.getStatusCode().is2xxSuccessful()) throw new ApiException(ErrorCode.AI_FAILED);
                screen.setContentType("text/event-stream;charset=UTF-8");
                pass(res.getBody(), screen.getOutputStream());
                return null;
            });
        } catch (RestClientException e) {
            Throwable cause = e.getMostSpecificCause();
            log.warn("Python 호출 실패: {} / {}", e.getClass().getSimpleName(), cause.getClass().getSimpleName()); // 내용엔 개인정보가 섞일 수 있어 종류만
            ErrorCode code = cause instanceof SocketTimeoutException ? ErrorCode.AI_TIMEOUT : ErrorCode.AI_FAILED;
            if (!screen.isCommitted()) throw new ApiException(code);
            tellError(code, screen);
        }
    }

    private static void pass(InputStream from, OutputStream to) throws IOException {
        byte[] some = new byte[8192];
        for (int n; (n = from.read(some)) >= 0; ) {
            to.write(some, 0, n);
            to.flush(); // 바로 내보내기. 안 하면 모아 뒀다가 한꺼번에 나간다
        }
    }

    /** 이미 200으로 보내기 시작한 뒤라 오류 번호를 못 바꾼다. 오류도 소식 하나로 알린다 */
    private void tellError(ErrorCode code, HttpServletResponse screen) {
        try {
            String body = json.writeValueAsString(GlobalExceptionHandler.body(code, code.message));
            screen.getOutputStream().write(("\n\nevent: error\ndata: " + body + "\n\n").getBytes(StandardCharsets.UTF_8));
            screen.flushBuffer();
        } catch (IOException gone) {
            log.info("화면이 먼저 닫힘");
        }
    }
}
