package com.youth.backend.assistant;

import com.youth.backend.eligibility.ConditionType;
import com.youth.backend.eligibility.Reason;
import com.youth.backend.profile.ProfileDto;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

import java.util.List;

/** 비서에게 말할 때 쓰는 상자들. 답은 상자에 담지 않고 Python이 준 그대로 넘긴다 (모양은 app/secretary.py) */
class AssistantDtos {
    /** 화면 → Spring. policyNo와 want는 비서가 보여 준 버튼을 눌렀을 때만 */
    record MessageRequest(@NotBlank(message = "할 말을 적어 주세요.") @Size(max = 2000, message = "2000자까지 보낼 수 있어요.") String message,
                          @Pattern(regexp = "[0-9A-Z]{1,30}", message = "정책 번호가 맞지 않아요.") String policyNo,
                          @Pattern(regexp = "서류|소개", message = "할 수 없는 일이에요.") String want) {
    }

    /** Spring → Python. 이름·이메일은 답하는 데 필요 없어서 안 보낸다 */
    record AiRequest(String message, ProfileDto profile, String policyNo, String want) {
    }

    /** 맞는 지원금에서 사람이 확인할 조건 하나 (내 프로필 값은 빼고 필요한 칸만) */
    record BenefitCheck(ConditionType condition, Reason reason, String evidence) {
    }

    /** 맞는 지원금 한 건. special은 드문 상황인 사람만 받는 것, periodKnown은 신청 기간이 확인된 것인지 여부.
     *  amount는 받는 돈(아직 안 읽었거나 공고에 없으면 null이나 빈 글),
     *  docs는 낼 서류(모르면 null), how는 신청 방법, docStatus는 최근에 서류를 찾아 본 결과(없으면 null) */
    record BenefitItem(String policyNo, String title, String org, String group, String amount, String support,
                       boolean matched, boolean special, boolean periodKnown, List<BenefitCheck> checks,
                       String docs, String how, String docStatus) {
    }
}
