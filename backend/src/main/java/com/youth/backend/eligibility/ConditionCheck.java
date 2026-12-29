package com.youth.backend.eligibility;

/**
 * 조건 하나를 본 기록.
 * required는 공고에 적힌 값, mine은 내 값, evidence는 사람이 읽고 확인할 공고 원문. 없으면 null
 */
public record ConditionCheck(
        ConditionType condition, ConditionResult result, String required, String mine, Reason reason, String evidence) {

    static ConditionCheck noLimit(ConditionType condition) {
        return new ConditionCheck(condition, ConditionResult.NO_LIMIT, null, null, Reason.NO_LIMIT, null);
    }

    static ConditionCheck compared(ConditionType condition, boolean met, String required, String mine) {
        return new ConditionCheck(condition, met ? ConditionResult.MET : ConditionResult.NOT_MET, required, mine,
                met ? Reason.MATCHED : Reason.NOT_MATCHED, null);
    }

    static ConditionCheck needsCheck(ConditionType condition, Reason reason, String required, String mine, String evidence) {
        return new ConditionCheck(condition, ConditionResult.NEEDS_CHECK, required, mine, reason, evidence);
    }
}
