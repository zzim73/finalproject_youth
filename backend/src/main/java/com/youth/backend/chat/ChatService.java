package com.youth.backend.chat;

import com.youth.backend.chat.ChatDtos.AnswerRequest;
import com.youth.backend.chat.ChatDtos.ChatRequest;
import com.youth.backend.chat.ChatDtos.SearchRequest;
import com.youth.backend.chat.ChatDtos.Starter;
import com.youth.backend.chat.ChatDtos.StartersResponse;
import com.youth.backend.eligibility.ConditionResult;
import com.youth.backend.eligibility.Eligibility;
import com.youth.backend.eligibility.EligibilityService;
import com.youth.backend.profile.ProfileDto;
import com.youth.backend.profile.ProfileService;
import org.springframework.stereotype.Service;
import tools.jackson.databind.JsonNode;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.BiConsumer;
import java.util.stream.Collectors;

/** 실무자: Python이 찾은 공고를 내 프로필로 판정해서, 판정과 함께 답을 부탁한다 */
@Service
class ChatService {
    private static final int SHOWN = 3;
    private static final Map<String, String> JUDGE = Map.of("step", "judge"); // app/rag/schemas.py의 Step과 같은 값
    private static final String NO_END = "9999-12-31"; // 상시 신청은 마감이 있는 것 뒤로

    private final ChatAiClient ai;
    private final ProfileService profiles;
    private final EligibilityService eligibility;

    ChatService(ChatAiClient ai, ProfileService profiles, EligibilityService eligibility) {
        this.ai = ai;
        this.profiles = profiles;
        this.eligibility = eligibility;
    }

    /** 안 맞는 정책의 질문은 빼고 관심 분야 → 조건이 다 맞는 것 → 마감이 가까운 것 순서로, 서로 다른 분야에서 고른다 */
    StartersResponse starters(Long userId) {
        ProfileDto profile = profiles.get(userId);
        // 거의 모든 정책이 나이를 봐서, 생일을 모르면 맞춘 질문이라고 할 수 없다
        if (profile.birthDate() == null) return new StartersResponse(List.of());

        List<JsonNode> found = new ArrayList<>();
        List<String> itemIds = new ArrayList<>();
        for (JsonNode s : ai.starters()) {
            found.add(s);
            for (JsonNode id : s.path("item_ids")) itemIds.add(id.asString());
        }
        Map<String, ConditionResult> results = eligibility.judge(itemIds, profile).stream()
                .collect(Collectors.toMap(Eligibility::itemId, Eligibility::result));
        List<String> interests = profile.interests() == null ? List.of() : profile.interests();
        Set<String> used = new HashSet<>();
        List<Starter> questions = found.stream()
                .filter(s -> best(s, results).compareTo(ConditionResult.NOT_MET) < 0)
                .sorted(Comparator.comparing((JsonNode s) -> !interests.contains(s.path("interest").asString("")))
                        .thenComparing(s -> best(s, results))
                        .thenComparing(s -> s.path("apply_end").asString(NO_END)))
                .filter(s -> used.add(s.path("interest").asString("")))
                .limit(SHOWN)
                .map(s -> new Starter(s.path("label").asString(""), s.path("question").asString(""))).toList();
        return new StartersResponse(questions);
    }

    /** 질문에 딸린 공고 중 가장 잘 맞는 것의 결과. 공고가 DB에 없으면 보여 주지 않게 미충족으로 본다 */
    private static ConditionResult best(JsonNode starter, Map<String, ConditionResult> results) {
        ConditionResult best = ConditionResult.NOT_MET;
        for (JsonNode id : starter.path("item_ids")) {
            ConditionResult r = results.getOrDefault(id.asString(), ConditionResult.NOT_MET);
            if (r.compareTo(best) < 0) best = r;
        }
        return best;
    }

    /** onEvent로 진행 단계를 알린다 */
    JsonNode ask(Long userId, ChatRequest request, BiConsumer<String, Object> onEvent) {
        String key = request.id() == null ? null : keyOf(userId, request.id());
        JsonNode found = ai.search(new SearchRequest(request.messages(), key), onEvent);
        JsonNode hits = found.path("hits");
        if (!hits.isEmpty()) onEvent.accept("step", JUDGE);
        // 바꾼 조건은 이번 답에만 쓰고 저장하지 않는다
        ProfileDto profile = request.profile() != null ? request.profile() : profiles.get(userId);
        List<String> itemIds = new ArrayList<>();
        for (JsonNode hit : hits) for (JsonNode id : hit.path("item_ids")) itemIds.add(id.asString());
        return ai.answer(new AnswerRequest(request.messages(), profile, request.household(), hits, eligibility.judge(itemIds, profile), found.get("ask"), key), onEvent);
    }

    JsonNode lastNews(Long userId, String id) {
        return ai.lastNews(keyOf(userId, id));
    }

    /** 회원 번호를 붙여, 이름을 알아도 다른 사람의 답은 찾지 못하게 한다 */
    private static String keyOf(Long userId, String id) {
        return userId + ":" + id;
    }
}
