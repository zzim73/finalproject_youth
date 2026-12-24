package com.youth.backend.item;

import java.time.LocalDate;
import java.util.List;
import java.util.Map;

/** 공고 답장 상자 (필드 이름은 팀 API 문서: DB 칸 이름을 camelCase로) */
public record ItemResponse(
        String itemId, String source, String category, String title, String org, String summary,
        List<String> regionSido, List<String> regionGu, Integer ageMin, Integer ageMax,
        LocalDate applyStart, LocalDate applyEnd, boolean alwaysOpen,
        String cashType, String url, List<String> tags,
        boolean isActive, // false면 이번 수집에 없던 공고 (대화·알림에 남은 옛 공고도 열리게 보여는 준다)
        Map<String, Object> detail) { // 종류마다 다른 상세 내용

    static ItemResponse from(Item i, Map<String, Object> detail) {
        return new ItemResponse(
                i.getItemId(), i.getSource(), i.getCategory(), i.getTitle(), i.getOrg(), i.getSummary(),
                i.getRegionSido(), i.getRegionGu(), i.getAgeMin(), i.getAgeMax(),
                i.getApplyStart(), i.getApplyEnd(), i.isAlwaysOpen(),
                i.getCashType(), i.getUrl(), i.getTags(),
                i.isActive(), detail);
    }
}
