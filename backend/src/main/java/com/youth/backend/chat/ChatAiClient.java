package com.youth.backend.chat;

import com.youth.backend.chat.ChatDtos.AnswerRequest;
import com.youth.backend.chat.ChatDtos.SearchRequest;
import com.youth.backend.common.ApiException;
import com.youth.backend.common.ErrorCode;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.MediaType;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;
import org.springframework.web.client.RestClientResponseException;
import tools.jackson.core.JacksonException;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.net.SocketTimeoutException;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.List;
import java.util.Map;
import java.util.function.BiConsumer;
import java.util.function.Supplier;

/** Python에 공고 검색과 답변을 부탁하는 심부름꾼. 진행 단계와 답을 차례로 받는다(SSE) */
@Component
class ChatAiClient {
    private static final Logger log = LoggerFactory.getLogger(ChatAiClient.class);
    private final RestClient python;
    private final JsonMapper json;

    ChatAiClient(@Value("${ai.url}") String url, @Value("${ai.key}") String key, @Value("${ai.timeout}") Duration timeout, JsonMapper json) {
        var http = new SimpleClientHttpRequestFactory();
        http.setConnectTimeout(Duration.ofSeconds(3)); // 꺼져 있으면 빨리 포기
        http.setReadTimeout(timeout);
        this.python = RestClient.builder().requestFactory(http).baseUrl(url).defaultHeader("X-Internal-Key", key).build();
        this.json = json;
    }

    /** 찾은 공고 목록(hits)과, 무엇을 찾는지 되물을 말(ask, 없으면 null) */
    JsonNode search(SearchRequest request, BiConsumer<String, Object> onEvent) {
        return stream("공고 검색", "/internal/ai/chat/search", request, "hits", onEvent);
    }

    /** 답과 출처 */
    JsonNode answer(AnswerRequest request, BiConsumer<String, Object> onEvent) {
        return stream("답변", "/internal/ai/chat/answer", request, "sources", onEvent);
    }

    /** 첫 화면 질문 후보. 내 정보는 보내지 않는다 */
    JsonNode starters() {
        return call("첫 화면 질문", "starters", () -> read(post("/internal/ai/chat/starters", Map.of()).retrieve().body(String.class))).path("starters");
    }

    /** 그 질문의 마지막 소식: {event, data} */
    JsonNode lastNews(String key) {
        return call("보관한 답", "data", () -> read(python.get().uri("/internal/ai/chat/answers/{key}", key).retrieve().body(String.class)));
    }

    private RestClient.RequestBodySpec post(String path, Object body) {
        return python.post().uri(path).contentType(MediaType.APPLICATION_JSON).body(json.writeValueAsBytes(body));
    }

    private JsonNode read(String reply) {
        return reply == null ? null : json.readTree(reply);
    }

    /** Python의 SSE를 끝까지 읽어 진행 단계는 onEvent로 넘기고 마지막 result를 돌려준다. 한 소식은 event 줄, data 줄, 빈 줄이다(app/routes/threads.py의 _sse) */
    private JsonNode stream(String what, String path, Object body, String field, BiConsumer<String, Object> onEvent) {
        return call(what, field, () -> post(path, body).exchange((req, res) -> {
            if (!res.getStatusCode().is2xxSuccessful()) {
                log.warn("{} 실패: Python 응답 {}", what, res.getStatusCode().value());
                throw explain(read(new String(res.getBody().readAllBytes(), StandardCharsets.UTF_8)).path("detail"));
            }
            var lines = new BufferedReader(new InputStreamReader(res.getBody(), StandardCharsets.UTF_8));
            String event = "";
            for (String line; (line = lines.readLine()) != null; ) {
                if (line.startsWith("event: ")) event = line.substring(7);
                if (!line.startsWith("data: ")) continue;
                JsonNode data = json.readTree(line.substring(6));
                if ("result".equals(event)) return data;
                if ("error".equals(event)) throw explain(data);
                onEvent.accept(event, data);
            }
            return null; // 답을 주기 전에 끊김
        }));
    }

    /** field는 답에 꼭 있어야 하는 목록이나 상자의 이름 */
    private JsonNode call(String what, String field, Supplier<JsonNode> request) {
        try {
            JsonNode out = request.get();
            if (out != null && out.path(field).isContainer()) return out;
            log.warn("{} 실패: 답의 모양이 틀림", what);
            throw new ApiException(ErrorCode.AI_FAILED);
        } catch (RestClientResponseException e) { // Python이 오류로 답함
            log.warn("{} 실패: Python 응답 {}", what, e.getStatusCode().value());
            try {
                throw explain(json.readTree(e.getResponseBodyAsByteArray()).path("detail"));
            } catch (JacksonException notJson) {
                log.warn("Python의 오류 안내를 읽지 못함");
                throw new ApiException(ErrorCode.AI_FAILED);
            }
        } catch (RestClientException e) {         // 답을 못 받음
            Throwable cause = e.getMostSpecificCause();
            log.warn("{} 실패: {}", what, cause.getClass().getSimpleName()); // 내용엔 개인정보가 섞일 수 있어 종류만
            throw new ApiException(cause instanceof SocketTimeoutException ? ErrorCode.AI_TIMEOUT : ErrorCode.AI_FAILED);
        } catch (JacksonException e) {
            log.warn("{} 실패: 답을 읽지 못함", what);
            throw new ApiException(ErrorCode.AI_FAILED);
        }
    }

    /** Python이 이유를 적어 보냈으면(검색 준비 실패 등) 그 안내를 그대로 보여 준다 */
    private static ApiException explain(JsonNode detail) {
        String message = detail.path("message").asString("");
        for (ErrorCode code : List.of(ErrorCode.INVALID_INPUT, ErrorCode.NOT_FOUND, ErrorCode.AI_FAILED))
            if (code.name().equals(detail.path("code").asString("")) && !message.isBlank()) return new ApiException(code, message);
        return new ApiException(ErrorCode.AI_FAILED);
    }
}
