package com.youth.backend.chat;

import com.youth.backend.eligibility.Eligibility;
import com.youth.backend.profile.ProfileDto;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotEmpty;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;
import tools.jackson.databind.JsonNode;

import java.util.List;

/** 채팅에서 주고받는 상자들. 답은 상자에 담지 않고 Python이 준 그대로 넘긴다 (모양은 app/routes/chat.py) */
class ChatDtos {
    /** 말 한 마디 */
    record Message(@NotNull(message = "누가 한 말인지 없어요.") @Pattern(regexp = "user|assistant", message = "누가 한 말인지 맞지 않아요.") String role,
                   @NotNull(message = "할 말을 적어 주세요.") String content) {
    }

    /** 화면 → Spring, 그대로 Python의 검색으로도 간다. 마지막 말이 이번 질문 */
    record ChatRequest(@NotEmpty(message = "할 말을 적어 주세요.") @Size(max = 20, message = "최근 20개까지 보낼 수 있어요.") List<@NotNull(message = "할 말을 적어 주세요.") @Valid Message> messages) {
    }

    /** Spring → Python의 답변. hits는 검색이 준 것을 그대로 돌려준다. 이름·이메일은 답하는 데 필요 없어서 안 보낸다 */
    record AnswerRequest(List<Message> messages, ProfileDto profile, JsonNode hits, List<Eligibility> verdicts) {
    }
}
