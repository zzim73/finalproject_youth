package com.youth.backend.eligibility;

import com.fasterxml.jackson.annotation.JsonValue;

/** 따져 보는 조건 종류 */
public enum ConditionType {
    AGE("나이"),
    REGION("지역"),
    JOB("취업 상태"),
    SCHOOL("학력"),
    MAJOR("전공"),
    SPECIAL("특화 분야"),
    MARITAL("결혼"),
    INCOME("소득"),
    EXTRA("추가 자격"),
    EXCLUSION("참여 제한");

    private final String label;

    ConditionType(String label) {
        this.label = label;
    }

    @JsonValue
    public String label() {
        return label;
    }
}
