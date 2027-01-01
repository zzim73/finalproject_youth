package com.youth.backend.chat;

import com.youth.backend.chat.ChatDtos.ChatRequest;
import com.youth.backend.chat.ChatDtos.StartersResponse;
import com.youth.backend.common.ApiException;
import com.youth.backend.common.ErrorCode;
import com.youth.backend.common.GlobalExceptionHandler;
import jakarta.servlet.http.HttpServletResponse;
import jakarta.validation.Valid;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RestController;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/** 창구: 청년몽땅 AI 채팅 (로그인한 사람만). 로그인하지 않은 사람은 화면이 Python의 /api/chat을 바로 부른다 */
@RestController
public class ChatController {
    private static final Logger log = LoggerFactory.getLogger(ChatController.class);
    private final ChatService chat;
    private final JsonMapper json;

    ChatController(ChatService chat, JsonMapper json) {
        this.chat = chat;
        this.json = json;
    }

    /** 첫 화면에 보여 줄, 내 조건에 맞는 질문 */
    @GetMapping("/api/chat/starters")
    StartersResponse starters(@AuthenticationPrincipal Long userId) {
        return chat.starters(userId);
    }

    @PostMapping("/api/chat")
    void ask(@AuthenticationPrincipal Long userId, @Valid @RequestBody ChatRequest request, HttpServletResponse response) {
        var screen = new ChatStream(response, json);
        try {
            screen.send("result", chat.ask(userId, request, screen::send));
        } catch (RuntimeException e) {
            if (!screen.started()) throw e; // 아직 아무것도 안 보냈으면 다른 API와 같은 오류로 답한다
            if (!(e instanceof ApiException)) log.error("채팅 답변 실패", e);
            ApiException known = e instanceof ApiException a ? a : new ApiException(ErrorCode.INTERNAL_ERROR);
            screen.send("error", GlobalExceptionHandler.body(known.code, known.getMessage()));
        }
    }

    /** 연결이 끊긴 화면이 그 질문의 마지막 소식(진행 단계나 답)을 다시 받는다. 내 질문의 것만 찾는다 */
    @GetMapping("/api/chat/answers/{id:" + ChatDtos.ANSWER_ID + "}")
    JsonNode lastNews(@AuthenticationPrincipal Long userId, @PathVariable String id) {
        return chat.lastNews(userId, id);
    }
}
