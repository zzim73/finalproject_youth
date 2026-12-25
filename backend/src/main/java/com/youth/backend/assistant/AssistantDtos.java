package com.youth.backend.assistant;

import com.youth.backend.profile.ProfileDto;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

/** 비서와 대화할 때 주고받는 상자들 */
class AssistantDtos {
    /** 화면 → Spring */
    record MessageRequest(@NotBlank(message = "할 말을 적어 주세요.") @Size(max = 2000, message = "2000자까지 보낼 수 있어요.") String message) {
    }

    /** Spring → Python. 이름·이메일은 답하는 데 필요 없어서 안 보낸다 */
    record AiRequest(String message, ProfileDto profile) {
    }

    /** Python → Spring → 화면 */
    record AssistantReply(String reply) {
    }
}
