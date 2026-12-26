package com.youth.backend.thread;

import com.youth.backend.common.ApiException;
import com.youth.backend.common.ErrorCode;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.io.ByteArrayResource;
import org.springframework.http.MediaType;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.util.LinkedMultiValueMap;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;
import org.springframework.web.client.RestClientResponseException;
import tools.jackson.core.JacksonException;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ObjectNode;

import java.net.SocketTimeoutException;
import java.time.Duration;
import java.util.List;

/** Python에 양식을 보내고 결과를 받아 오는 심부름꾼. 비서(AiClient)보다 오래 걸려서 따로 둔다 */
@Component
class ThreadAiClient {
    private static final Logger log = LoggerFactory.getLogger(ThreadAiClient.class);
    private final RestClient python;
    private final JsonMapper json;

    /** 파일 하나: 사용자가 올린 이름과 내용 */
    record Upload(String name, byte[] data) {
    }

    ThreadAiClient(@Value("${ai.url}") String url, @Value("${ai.key}") String key,
                   @Value("${thread.form-timeout:120s}") Duration timeout, JsonMapper json) {
        var http = new SimpleClientHttpRequestFactory();
        http.setConnectTimeout(Duration.ofSeconds(3)); // 꺼져 있으면 빨리 포기
        http.setReadTimeout(timeout);                  // Python은 110초 안에 답하거나 포기한다
        this.python = RestClient.builder().requestFactory(http).baseUrl(url).defaultHeader("X-Internal-Key", key).build();
        this.json = json;
    }

    /** 양식 읽기. 칸의 모양은 양식마다 달라서 JSON 그대로 받는다 */
    ObjectNode parseForms(List<Upload> files) {
        var body = new LinkedMultiValueMap<String, Object>();
        for (Upload f : files) {
            body.add("files", new ByteArrayResource(f.data()) {
                @Override
                public String getFilename() { // 이름이 있어야 Python이 파일로 알아본다
                    return f.name();
                }
            });
        }
        try {
            String reply = python.post().uri("/internal/ai/forms/parse").contentType(MediaType.MULTIPART_FORM_DATA)
                    .body(body).retrieve().body(String.class);
            if (reply != null && json.readTree(reply) instanceof ObjectNode form && form.path("fields").isArray()) return form;
            throw new ApiException(ErrorCode.AI_FAILED);
        } catch (RestClientResponseException e) { // Python이 오류로 답함
            log.warn("양식 읽기 실패: Python 응답 {}", e.getStatusCode().value());
            throw explain(e);
        } catch (RestClientException e) {         // 답을 못 받음
            Throwable cause = e.getMostSpecificCause();
            log.warn("양식 읽기 실패: {}", cause.getClass().getSimpleName()); // 내용은 남기지 않는다
            throw new ApiException(cause instanceof SocketTimeoutException ? ErrorCode.AI_TIMEOUT : ErrorCode.AI_FAILED);
        } catch (JacksonException e) {
            log.warn("양식 읽기 실패: 답의 모양이 틀림");
            throw new ApiException(ErrorCode.AI_FAILED);
        }
    }

    /** 사용자가 고칠 수 있는 문제(못 읽는 파일 등)는 Python의 안내를 그대로 보여 준다 */
    private ApiException explain(RestClientResponseException e) {
        try {
            JsonNode detail = json.readTree(e.getResponseBodyAsByteArray()).path("detail");
            String message = detail.path("message").asString("");
            for (ErrorCode code : List.of(ErrorCode.UNSUPPORTED_FILE, ErrorCode.INVALID_INPUT, ErrorCode.AI_FAILED))
                if (code.name().equals(detail.path("code").asString("")) && !message.isBlank()) return new ApiException(code, message);
        } catch (JacksonException ignored) { // 약속한 모양이 아니면 아래의 일반 안내
        }
        return new ApiException(ErrorCode.AI_FAILED);
    }
}
