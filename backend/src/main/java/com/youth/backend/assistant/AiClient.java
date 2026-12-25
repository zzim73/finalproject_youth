package com.youth.backend.assistant;

import com.youth.backend.assistant.AssistantDtos.AiRequest;
import com.youth.backend.assistant.AssistantDtos.AssistantReply;
import com.youth.backend.common.ApiException;
import com.youth.backend.common.ErrorCode;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;

import java.net.SocketTimeoutException;
import java.time.Duration;

/** Python에 전화하는 심부름꾼 (Repository가 DB에 다녀오듯, 얘는 Python AI 서버에 다녀온다) */
@Component
public class AiClient {
    private static final Logger log = LoggerFactory.getLogger(AiClient.class);
    private final RestClient python;

    public AiClient(@Value("${ai.url}") String url, @Value("${ai.key}") String key, @Value("${ai.timeout}") Duration timeout) {
        var http = new SimpleClientHttpRequestFactory();
        http.setConnectTimeout(Duration.ofSeconds(3)); // 꺼져 있으면 빨리 포기
        http.setReadTimeout(timeout);                  // AI가 답을 만드는 동안 기다리는 시간
        this.python = RestClient.builder().requestFactory(http).baseUrl(url).defaultHeader("X-Internal-Key", key).build();
    }

    AssistantReply assistant(AiRequest request) {
        try {
            AssistantReply reply = python.post().uri("/internal/ai/assistant").body(request).retrieve().body(AssistantReply.class);
            if (reply == null || reply.reply() == null) throw new ApiException(ErrorCode.AI_FAILED);
            return reply;
        } catch (RestClientException e) {
            Throwable cause = e.getMostSpecificCause();
            log.warn("Python 호출 실패: {} / {}", e.getClass().getSimpleName(), cause.getClass().getSimpleName()); // 내용엔 개인정보가 섞일 수 있어 종류만
            throw new ApiException(cause instanceof SocketTimeoutException ? ErrorCode.AI_TIMEOUT : ErrorCode.AI_FAILED);
        }
    }
}
