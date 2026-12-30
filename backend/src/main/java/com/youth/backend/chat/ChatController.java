package com.youth.backend.chat;

import com.youth.backend.chat.ChatDtos.ChatRequest;
import com.youth.backend.chat.ChatDtos.StartersResponse;
import jakarta.validation.Valid;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RestController;
import tools.jackson.databind.JsonNode;

/** 창구: 청년몽땅 AI 채팅 (로그인한 사람만). 로그인하지 않은 사람은 화면이 Python의 /api/chat을 바로 부른다 */
@RestController
public class ChatController {
    private final ChatService chat;

    ChatController(ChatService chat) {
        this.chat = chat;
    }

    /** 첫 화면에 보여 줄, 내 조건에 맞는 질문 */
    @GetMapping("/api/chat/starters")
    StartersResponse starters(@AuthenticationPrincipal Long userId) {
        return chat.starters(userId);
    }

    @PostMapping("/api/chat")
    JsonNode ask(@AuthenticationPrincipal Long userId, @Valid @RequestBody ChatRequest request) {
        return chat.ask(userId, request);
    }
}
