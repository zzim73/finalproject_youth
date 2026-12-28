package com.youth.backend.assistant;

import com.youth.backend.assistant.AssistantDtos.AiRequest;
import com.youth.backend.assistant.AssistantDtos.MessageRequest;
import com.youth.backend.profile.ProfileService;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.stereotype.Service;

/** 실무자: 내 프로필을 꺼내 말과 함께 Python에 넘긴다. 답은 AiClient가 오는 대로 화면에 보낸다 */
@Service
public class AssistantService {
    private final ProfileService profiles;
    private final AiClient ai;

    public AssistantService(ProfileService profiles, AiClient ai) {
        this.profiles = profiles;
        this.ai = ai;
    }

    void talk(Long userId, MessageRequest request, HttpServletResponse screen) {
        ai.assistant(new AiRequest(request.message(), profiles.get(userId), request.policyNo(), request.want()), screen);
    }
}
