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
    /** 화면이 질문마다 만드는 이름. 연결이 끊기면 이 이름으로 답을 다시 찾는다 */
    static final String ANSWER_ID = "[0-9a-f]{32}";

    /** 말 한 마디 */
    record Message(@NotNull(message = "누가 한 말인지 없어요.") @Pattern(regexp = "user|assistant", message = "누가 한 말인지 맞지 않아요.") String role,
                   @NotNull(message = "할 말을 적어 주세요.") String content) {
    }

    /** 프로필에 없는 가족·집 조건. 화면에서 그 대화에만 고른 값이고 저장하지 않는다. null은 "모름" */
    record Household(@Pattern(regexp = "50% 이하|50% 초과 100% 이하|100% 초과 150% 이하|150% 초과", message = "가구 소득을 목록에서 골라 주세요.") String medianIncome,
                     Boolean homeless, Boolean hasChildren) {
    }

    /** 화면 → Spring. 마지막 말이 이번 질문. profile은 '다른 조건으로 확인하기'로 바꾼 프로필이고, 없으면 저장된 내 프로필로 답한다 */
    record ChatRequest(@NotEmpty(message = "할 말을 적어 주세요.") @Size(max = 20, message = "최근 20개까지 보낼 수 있어요.") List<@NotNull(message = "할 말을 적어 주세요.") @Valid Message> messages,
                       @Valid ProfileDto profile, @Valid Household household,
                       @Pattern(regexp = ANSWER_ID, message = "질문의 이름이 맞지 않아요.") String id) {
    }

    /** 첫 화면에 보여 줄 질문 하나 */
    record Starter(String label, String question) {
    }

    /** 첫 화면. questions가 셋보다 적으면 화면이 누구에게나 맞는 질문으로 채운다 */
    record StartersResponse(List<Starter> questions) {
    }

    /** Spring → Python의 검색. 검색에는 말만 있으면 되어 내 정보는 보내지 않는다 */
    record SearchRequest(List<Message> messages, String id) {
    }

    /** Spring → Python의 답변. hits와 ask는 검색이 준 것을 그대로 돌려준다. 이름·이메일은 답하는 데 필요 없어서 안 보낸다 */
    record AnswerRequest(List<Message> messages, ProfileDto profile, Household household, JsonNode hits, List<Eligibility> verdicts, JsonNode ask, String id) {
    }
}
