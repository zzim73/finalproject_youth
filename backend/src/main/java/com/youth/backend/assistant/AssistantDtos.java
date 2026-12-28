package com.youth.backend.assistant;

import com.youth.backend.profile.ProfileDto;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

/** 비서에게 말할 때 쓰는 상자들. 답은 상자에 담지 않고 Python이 준 그대로 넘긴다 (모양은 app/secretary.py) */
class AssistantDtos {
    /** 화면 → Spring. policyNo와 want는 비서가 보여 준 버튼을 눌렀을 때만 */
    record MessageRequest(@NotBlank(message = "할 말을 적어 주세요.") @Size(max = 2000, message = "2000자까지 보낼 수 있어요.") String message,
                          @Pattern(regexp = "\\d{1,30}", message = "정책 번호가 맞지 않아요.") String policyNo,
                          @Pattern(regexp = "서류|소개", message = "할 수 없는 일이에요.") String want) {
    }

    /** Spring → Python. 이름·이메일은 답하는 데 필요 없어서 안 보낸다 */
    record AiRequest(String message, ProfileDto profile, String policyNo, String want) {
    }
}
