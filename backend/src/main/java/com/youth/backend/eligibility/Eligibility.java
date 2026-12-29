package com.youth.backend.eligibility;

import java.util.List;

/**
 * 공고 하나의 자격 판정.
 * '충족'은 "적혀 있는 조건은 맞는다"는 뜻이다. 본문에 다른 조건이 더 있을 수 있어 "받을 수 있다"로 안내하면 안 된다
 */
public record Eligibility(String itemId, ConditionResult result, List<ConditionCheck> checks) {

    /** 하나라도 안 맞으면 미충족, 그다음 하나라도 모르면 확인 필요, 나머지는 충족 */
    static Eligibility of(String itemId, List<ConditionCheck> checks) {
        ConditionResult result = has(checks, ConditionResult.NOT_MET) ? ConditionResult.NOT_MET
                : has(checks, ConditionResult.NEEDS_CHECK) ? ConditionResult.NEEDS_CHECK
                : ConditionResult.MET;
        return new Eligibility(itemId, result, checks);
    }

    private static boolean has(List<ConditionCheck> checks, ConditionResult result) {
        return checks.stream().anyMatch(c -> c.result() == result);
    }
}
