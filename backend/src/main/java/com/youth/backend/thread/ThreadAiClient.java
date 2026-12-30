package com.youth.backend.thread;

import com.youth.backend.common.ApiException;
import com.youth.backend.common.ErrorCode;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.io.ByteArrayResource;
import org.springframework.http.HttpEntity;
import org.springframework.http.HttpHeaders;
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

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStreamReader;
import java.net.SocketTimeoutException;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.List;
import java.util.function.BiConsumer;

/** Python에 양식 읽기, 질문, 초안을 부탁하고 결과를 받아 오는 심부름꾼. 비서(AiClient)보다 오래 걸려서 따로 둔다 */
@Component
class ThreadAiClient {
    private static final Logger log = LoggerFactory.getLogger(ThreadAiClient.class);
    private final RestClient reading, writing;
    private final JsonMapper json;

    /** 파일 하나: 사용자가 올린 이름과 내용 */
    record Upload(String name, byte[] data) {
    }

    ThreadAiClient(@Value("${ai.url}") String url, @Value("${ai.key}") String key,
                   @Value("${thread.form-timeout:120s}") Duration form,    // Python은 110초 안에 답하거나 포기한다
                   @Value("${thread.draft-timeout:60s}") Duration draft,   // Python은 55초
                   JsonMapper json) {
        this.reading = client(url, key, form);
        this.writing = client(url, key, draft);
        this.json = json;
    }

    private static RestClient client(String url, String key, Duration timeout) {
        var http = new SimpleClientHttpRequestFactory();
        http.setConnectTimeout(Duration.ofSeconds(3)); // 꺼져 있으면 빨리 포기
        http.setReadTimeout(timeout);
        return RestClient.builder().requestFactory(http).baseUrl(url).defaultHeader("X-Internal-Key", key).build();
    }

    /** 양식 읽기. 칸의 모양은 양식마다 달라서 JSON 그대로 받는다 */
    ObjectNode parseForms(List<Upload> files) {
        return call("양식 읽기", "fields", reading.post().uri("/internal/ai/forms/parse")
                .contentType(MediaType.MULTIPART_FORM_DATA).body(multipart(files)));
    }

    /** 양식 읽기(SSE). 진행 단계(step)를 onEvent로 넘기고 마지막 result를 돌려준다 */
    ObjectNode parseFormsStream(List<Upload> files, BiConsumer<String, ObjectNode> onEvent) {
        return stream("양식 읽기", "fields", reading.post().uri("/internal/ai/forms/parse/stream")
                .contentType(MediaType.MULTIPART_FORM_DATA).body(multipart(files)), onEvent);
    }

    private static LinkedMultiValueMap<String, Object> multipart(List<Upload> files) {
        var body = new LinkedMultiValueMap<String, Object>();
        for (Upload f : files) {
            body.add("files", new ByteArrayResource(f.data()) {
                @Override
                public String getFilename() { // 이름이 있어야 Python이 파일로 알아본다
                    return f.name();
                }
            });
        }
        return body;
    }

    /** 칸마다 쓸 자리 찾기. files의 이름은 올린 순서(1.hwpx), fields는 양식에서 읽은 칸 목록 */
    ObjectNode spots(List<Upload> files, String fields) {
        var body = multipart(files);
        var text = new HttpHeaders();
        text.setContentType(new MediaType(MediaType.TEXT_PLAIN, StandardCharsets.UTF_8));
        body.add("fields", new HttpEntity<>(fields, text));
        return call("자리 찾기", "spots", writing.post().uri("/internal/ai/forms/spots").contentType(MediaType.MULTIPART_FORM_DATA).body(body));
    }

    /** 서술 칸 질문 만들기 */
    ObjectNode questions(JsonNode body) {
        return call("질문 만들기", "questions", writing.post().uri("/internal/ai/questions")
                .contentType(MediaType.APPLICATION_JSON).body(json.writeValueAsBytes(body)));
    }

    /** 초안 쓰기와 검토. 답이 부족하면 초안 대신 추가 질문(questions)이 온다 */
    ObjectNode draft(JsonNode body) {
        return call("초안 쓰기", "sections", writing.post().uri("/internal/ai/drafts")
                .contentType(MediaType.APPLICATION_JSON).body(json.writeValueAsBytes(body)));
    }

    /** 초안 쓰기·채팅 수정(SSE). step·draft.delta를 onEvent로 넘기고 마지막 result를 돌려준다 */
    ObjectNode draftStream(JsonNode body, BiConsumer<String, ObjectNode> onEvent) {
        return stream("초안 쓰기", "sections", writing.post().uri("/internal/ai/drafts/stream")
                .contentType(MediaType.APPLICATION_JSON).body(json.writeValueAsBytes(body)), onEvent);
    }

    /** Python SSE를 끝까지 읽어 진행 소식은 onEvent로 넘기고, 마지막 result를 돌려준다 */
    private ObjectNode stream(String what, String list, RestClient.RequestHeadersSpec<?> request, BiConsumer<String, ObjectNode> onEvent) {
        try {
            return request.exchange((req, res) -> {
                if (!res.getStatusCode().is2xxSuccessful()) {
                    log.warn("{} 스트림 실패: Python 응답 {}", what, res.getStatusCode().value());
                    throw explainBytes(res.getBody().readAllBytes());
                }
                ObjectNode result = null;
                String event = null;
                StringBuilder data = new StringBuilder();
                try (var reader = new BufferedReader(new InputStreamReader(res.getBody(), StandardCharsets.UTF_8))) {
                    String line;
                    while ((line = reader.readLine()) != null) {
                        if (line.startsWith("event:")) {
                            event = line.substring(6).strip();
                        } else if (line.startsWith("data:")) {
                            if (!data.isEmpty()) data.append('\n');
                            data.append(line.substring(5).stripLeading());
                        } else if (line.isEmpty() && event != null) {
                            result = handleEvent(event, data.toString(), onEvent, result);
                            event = null;
                            data.setLength(0);
                        }
                    }
                    if (event != null && !data.isEmpty()) result = handleEvent(event, data.toString(), onEvent, result);
                }
                if (result != null && result.path(list).isArray()) return result;
                throw new ApiException(ErrorCode.AI_FAILED);
            });
        } catch (ApiException e) {
            throw e;
        } catch (RestClientException e) {
            Throwable cause = e.getMostSpecificCause();
            log.warn("{} 스트림 실패: {}", what, cause.getClass().getSimpleName());
            throw new ApiException(cause instanceof SocketTimeoutException ? ErrorCode.AI_TIMEOUT : ErrorCode.AI_FAILED);
        } catch (JacksonException e) {
            log.warn("{} 스트림 실패: 답의 모양이 틀림", what);
            throw new ApiException(ErrorCode.AI_FAILED);
        }
    }

    private ObjectNode handleEvent(String event, String raw, BiConsumer<String, ObjectNode> onEvent, ObjectNode result) {
        if (!(json.readTree(raw) instanceof ObjectNode payload)) throw new ApiException(ErrorCode.AI_FAILED);
        if ("result".equals(event)) return payload;
        if ("error".equals(event)) throw explainNode(payload);
        onEvent.accept(event, payload);
        return result;
    }

    /** list는 답에 꼭 있어야 하는 목록의 이름 */
    private ObjectNode call(String what, String list, RestClient.RequestHeadersSpec<?> request) {
        try {
            String reply = request.retrieve().body(String.class);
            if (reply != null && json.readTree(reply) instanceof ObjectNode out && out.path(list).isArray()) return out;
            throw new ApiException(ErrorCode.AI_FAILED);
        } catch (RestClientResponseException e) { // Python이 오류로 답함
            log.warn("{} 실패: Python 응답 {}", what, e.getStatusCode().value());
            throw explain(e);
        } catch (RestClientException e) {         // 답을 못 받음
            Throwable cause = e.getMostSpecificCause();
            log.warn("{} 실패: {}", what, cause.getClass().getSimpleName()); // 내용은 남기지 않는다
            throw new ApiException(cause instanceof SocketTimeoutException ? ErrorCode.AI_TIMEOUT : ErrorCode.AI_FAILED);
        } catch (JacksonException e) {
            log.warn("{} 실패: 답의 모양이 틀림", what);
            throw new ApiException(ErrorCode.AI_FAILED);
        }
    }

    /** 사용자가 고칠 수 있는 문제(못 읽는 파일 등)는 Python의 안내를 그대로 보여 준다 */
    private ApiException explain(RestClientResponseException e) {
        return explainBytes(e.getResponseBodyAsByteArray());
    }

    private ApiException explainBytes(byte[] bytes) {
        try {
            return explainNode(json.readTree(bytes).path("detail"));
        } catch (JacksonException ignored) { // 약속한 모양이 아니면 아래의 일반 안내
            return new ApiException(ErrorCode.AI_FAILED);
        }
    }

    private static ApiException explainNode(JsonNode detail) {
        String message = detail.path("message").asString("");
        for (ErrorCode code : List.of(ErrorCode.UNSUPPORTED_FILE, ErrorCode.INVALID_INPUT, ErrorCode.AI_FAILED))
            if (code.name().equals(detail.path("code").asString("")) && !message.isBlank()) return new ApiException(code, message);
        return new ApiException(ErrorCode.AI_FAILED);
    }
}
