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

import java.net.SocketTimeoutException;
import java.time.Duration;
import java.util.List;
import java.util.Map;

/** Python에 공고 검색과 답변을 부탁하는 심부름꾼. 비서(AiClient)와 달리 답을 한 번에 받는다 */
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
    JsonNode search(SearchRequest request) {
        return call("공고 검색", "/internal/ai/chat/search", request, "hits");
    }

    /** 답과 출처 */
    JsonNode answer(AnswerRequest request) {
        return call("답변", "/internal/ai/chat/answer", request, "sources");
    }

    /** 첫 화면 질문 후보. 내 정보는 보내지 않는다 */
    JsonNode starters() {
        return call("첫 화면 질문", "/internal/ai/chat/starters", Map.of(), "starters").path("starters");
    }

    /** list는 답에 꼭 있어야 하는 목록의 이름 */
    private JsonNode call(String what, String path, Object body, String list) {
        try {
            String reply = python.post().uri(path).contentType(MediaType.APPLICATION_JSON).body(json.writeValueAsBytes(body))
                    .retrieve().body(String.class);
            JsonNode out = reply == null ? null : json.readTree(reply);
            if (out != null && out.path(list).isArray()) return out;
            log.warn("{} 실패: 답의 모양이 틀림", what);
            throw new ApiException(ErrorCode.AI_FAILED);
        } catch (RestClientResponseException e) { // Python이 오류로 답함
            log.warn("{} 실패: Python 응답 {}", what, e.getStatusCode().value());
            throw explain(e);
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
    private ApiException explain(RestClientResponseException e) {
        try {
            JsonNode detail = json.readTree(e.getResponseBodyAsByteArray()).path("detail");
            String message = detail.path("message").asString("");
            for (ErrorCode code : List.of(ErrorCode.INVALID_INPUT, ErrorCode.AI_FAILED))
                if (code.name().equals(detail.path("code").asString("")) && !message.isBlank()) return new ApiException(code, message);
        } catch (JacksonException notJson) {
            log.warn("Python의 오류 안내를 읽지 못함"); // 아래의 일반 안내로 답한다
        }
        return new ApiException(ErrorCode.AI_FAILED);
    }
}
