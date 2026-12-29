package com.youth.backend.chat;

import com.youth.backend.chat.ChatDtos.AnswerRequest;
import com.youth.backend.chat.ChatDtos.ChatRequest;
import com.youth.backend.eligibility.EligibilityService;
import com.youth.backend.profile.ProfileDto;
import com.youth.backend.profile.ProfileService;
import org.springframework.stereotype.Service;
import tools.jackson.databind.JsonNode;

import java.util.ArrayList;
import java.util.List;

/** 실무자: Python이 찾은 공고를 내 프로필로 판정해서, 판정과 함께 답을 부탁한다 */
@Service
class ChatService {
    private final ChatAiClient ai;
    private final ProfileService profiles;
    private final EligibilityService eligibility;

    ChatService(ChatAiClient ai, ProfileService profiles, EligibilityService eligibility) {
        this.ai = ai;
        this.profiles = profiles;
        this.eligibility = eligibility;
    }

    JsonNode ask(Long userId, ChatRequest request) {
        JsonNode hits = ai.search(request);
        ProfileDto profile = profiles.get(userId);
        List<String> itemIds = new ArrayList<>();
        for (JsonNode hit : hits) for (JsonNode id : hit.path("item_ids")) itemIds.add(id.asString());
        return ai.answer(new AnswerRequest(request.messages(), profile, hits, eligibility.judge(itemIds, profile)));
    }
}
