package com.youth.backend.assistant;

import com.youth.backend.assistant.AssistantDtos.AiRequest;
import com.youth.backend.assistant.AssistantDtos.AssistantReply;
import com.youth.backend.profile.ProfileService;
import org.springframework.stereotype.Service;

/** 실무자: 내 프로필을 꺼내 말과 함께 Python에 넘기고 답을 받아 온다 */
@Service
public class AssistantService {
    private final ProfileService profiles;
    private final AiClient ai;

    public AssistantService(ProfileService profiles, AiClient ai) {
        this.profiles = profiles;
        this.ai = ai;
    }

    AssistantReply talk(Long userId, String message) {
        return ai.assistant(new AiRequest(message, profiles.get(userId)));
    }
}
