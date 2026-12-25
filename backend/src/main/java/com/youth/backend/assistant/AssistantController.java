package com.youth.backend.assistant;

import com.youth.backend.assistant.AssistantDtos.AssistantReply;
import com.youth.backend.assistant.AssistantDtos.MessageRequest;
import jakarta.validation.Valid;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RestController;

/** 창구: 비서에게 말 걸기 (로그인한 사람만) */
@RestController
public class AssistantController {
    private final AssistantService assistant;

    public AssistantController(AssistantService assistant) {
        this.assistant = assistant;
    }

    @PostMapping("/api/assistant/messages")
    AssistantReply talk(@AuthenticationPrincipal Long userId, @Valid @RequestBody MessageRequest request) {
        return assistant.talk(userId, request.message());
    }
}
