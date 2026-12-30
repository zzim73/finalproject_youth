package com.youth.backend.assistant;

import com.youth.backend.assistant.AssistantDtos.BenefitItem;
import com.youth.backend.assistant.AssistantDtos.MessageRequest;
import jakarta.servlet.http.HttpServletResponse;
import jakarta.validation.Valid;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

/** 창구: 비서에게 말 걸기·맞는 지원금 보기 (로그인한 사람만) */
@RestController
public class AssistantController {
    private final AssistantService assistant;

    public AssistantController(AssistantService assistant) {
        this.assistant = assistant;
    }

    @PostMapping("/api/assistant/messages")
    void talk(@AuthenticationPrincipal Long userId, @Valid @RequestBody MessageRequest request, HttpServletResponse screen) {
        assistant.talk(userId, request, screen);
    }

    @GetMapping("/api/assistant/benefits")
    List<BenefitItem> benefits(@AuthenticationPrincipal Long userId) {
        return assistant.benefits(userId);
    }
}
