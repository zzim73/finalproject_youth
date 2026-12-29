package com.youth.backend.eligibility;

import com.fasterxml.jackson.annotation.JsonValue;

/** 조건 하나를 본 결과. 정책 전체 결과에도 같은 말을 쓴다 (전체 결과에 NO_LIMIT은 나오지 않음) */
public enum ConditionResult {
    // 순서가 곧 보여 주는 순서다. 확인 필요를 숨기면 정책의 절반이 사라져서 충족 바로 다음에 둔다
    NO_LIMIT("조건 없음"),
    MET("충족"),
    NEEDS_CHECK("확인 필요"),
    NOT_MET("미충족");

    private final String label;

    ConditionResult(String label) {
        this.label = label;
    }

    @JsonValue // 답변 에이전트와 화면에는 한글로 나간다
    public String label() {
        return label;
    }
}
