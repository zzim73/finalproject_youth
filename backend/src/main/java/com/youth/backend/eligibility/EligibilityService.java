package com.youth.backend.eligibility;

import com.youth.backend.profile.ProfileDto;
import org.springframework.stereotype.Service;

import java.time.LocalDate;
import java.time.ZoneId;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.function.Function;
import java.util.stream.Collectors;

/** 실무자: 공고 여러 건이 이 사람에게 맞는지 판정한다. 챗봇과 비서가 같은 규칙을 쓰게 여기 하나만 둔다 */
@Service
public class EligibilityService {
    // 서버 시계는 UTC라서 그대로 쓰면 한국 아침 9시까지 어제 나이로 계산된다
    private static final ZoneId KOREA = ZoneId.of("Asia/Seoul");

    private final ItemConditionsRepository items;

    EligibilityService(ItemConditionsRepository items) {
        this.items = items;
    }

    /**
     * 충족 → 확인 필요 → 미충족 순서로 돌려준다. 같은 결과끼리는 받은 순서(검색 순위)를 지킨다.
     * DB에 없는 번호는 빠진다
     */
    public List<Eligibility> judge(List<String> itemIds, ProfileDto profile) {
        LocalDate today = LocalDate.now(KOREA);
        Map<String, ItemConditions> found = items.findAll(itemIds).stream()
                .collect(Collectors.toMap(ItemConditions::itemId, Function.identity()));
        return itemIds.stream().distinct().map(found::get).filter(Objects::nonNull)
                .map(item -> EligibilityRules.judge(item, profile, today))
                .sorted(Comparator.comparing(Eligibility::result)) // 같은 값은 원래 순서가 유지된다
                .toList();
    }
}
