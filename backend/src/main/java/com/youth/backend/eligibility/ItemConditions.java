package com.youth.backend.eligibility;

import java.util.List;

/** 판정에 필요한 공고의 칸만 모은 것. 목록이나 값이 없으면 null이나 빈 목록 */
record ItemConditions(
        String itemId, String source, String title, String org,
        Integer ageMin, Integer ageMax, List<String> regions,
        List<String> jobs, List<String> schools, List<String> majors, List<String> specials, String marital,
        String incomeType, Long incomeMax, String incomeText,
        String description, String support, // 칸과 본문이 서로 다른지 대조할 때만 쓴다
        String extraText, String exclusionText,
        String sourceText) { // 정책이 아닌 공고의 자격 글 (채용의 지원 자격, 문화행사의 이용 대상)

    /** 정책 본문 전체. 칸과 대조할 때 쓴다 */
    String body() {
        return String.join("\n", nullToEmpty(description), nullToEmpty(support), nullToEmpty(extraText), nullToEmpty(exclusionText));
    }

    private static String nullToEmpty(String s) {
        return s == null ? "" : s;
    }
}
