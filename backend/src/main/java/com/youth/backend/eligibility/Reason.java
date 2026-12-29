package com.youth.backend.eligibility;

import com.fasterxml.jackson.annotation.JsonValue;

/** 왜 그런 결과인지. 답변 에이전트가 지어내지 않도록 이유도 정해진 것만 쓴다 */
public enum Reason {
    NO_LIMIT("제한이 없어요"),
    MATCHED("공고 조건과 맞아요"),
    NOT_MATCHED("공고 조건과 맞지 않아요"),
    PROFILE_EMPTY("프로필에 아직 안 적은 내용이에요"),
    PROFILE_UNCLEAR("프로필 내용만으로는 해당하는지 알 수 없어요"),
    OTHER_LISTED("공고에 '기타' 조건이 더 있어요"),
    TEXT_ONLY("조건이 글로만 적혀 있어요"),
    VALUE_EMPTY("공고에 조건 내용이 비어 있어요"),
    VALUE_CONFLICT("공고의 칸과 본문이 서로 달라요"),
    DIFFERENT_BASIS("공고의 기준이 달라 바로 비교할 수 없어요");

    private final String label;

    Reason(String label) {
        this.label = label;
    }

    @JsonValue
    public String label() {
        return label;
    }
}
