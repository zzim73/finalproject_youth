package com.youth.backend.thread;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import tools.jackson.databind.JsonNode;

import java.time.OffsetDateTime;
import java.util.List;
import java.util.Map;

/** 문서 작성 스레드에서 주고받는 모양 (필드 이름은 팀 API 문서) */
class ThreadDtos {
    record OpenRequest(@NotBlank(message = "공고를 골라 주세요.") String itemId,
                       @NotBlank(message = "문서 종류를 골라 주세요.") String threadType) {
    }

    record OpenResponse(Long threadId, String status) {
    }

    /** 목록의 한 줄 */
    record ThreadRow(Long threadId, String title, String status, OffsetDateTime updatedAt) {
        static ThreadRow from(DocThread t) {
            return new ThreadRow(t.getThreadId(), t.getTitle(), t.getStatus(), t.getUpdatedAt());
        }
    }

    record ThreadList(List<ThreadRow> items, String nextCursor) {
    }

    /**
     * 임시저장. updatedAt은 화면이 마지막으로 받은 값: 그 사이 다른 곳에서 바뀌었으면 저장하지 않는다.
     * replies는 저장된 질문과 같은 순서의 답. 보내지 않으면 예전 답을 그대로 둔다.
     * sections는 직접 고친 글(칸 번호 → 글). 가장 최근 초안을 고친다
     */
    record AnswersRequest(@NotNull(message = "새로고침한 뒤 다시 저장해 주세요.") OffsetDateTime updatedAt, String applicantType,
                          Map<String, String> common, Map<String, String> values, List<String> replies,
                          Map<String, String> sections) {
    }

    record AnswersSaved(OffsetDateTime updatedAt, JsonNode answers) {
    }

    /** 질문이나 초안을 만들어 달라는 부탁. 답은 먼저 저장해 두고 부른다. baseVersion을 보내면 AI를 부르지 않고 그 글로 돌아간다.
     * instruction은 채팅으로 한 말. agreed는 직접 고친 글을 가려서 AI에 보내도 된다고 했는지 */
    record WriteRequest(@NotNull(message = "새로고침한 뒤 다시 시도해 주세요.") OffsetDateTime updatedAt, Integer baseVersion,
                        String instruction, Boolean agreed) {
    }

    /** 승인. 고친 것은 먼저 저장해 두고 부른다 */
    record ConfirmRequest(@NotNull(message = "새로고침한 뒤 다시 시도해 주세요.") OffsetDateTime updatedAt) {
    }

    record Confirmed(OffsetDateTime updatedAt, String status) {
    }

    /** draft가 null이면 질문만 늘었거나, 채팅에서 고치지 않고 답만 한 것이다. reply는 채팅의 답 */
    record WriteResult(OffsetDateTime updatedAt, JsonNode answers, JsonNode draft, String reply) {
    }

    /** 양식 파일 하나. ready가 false면 message가 까닭. filled는 채운 칸 수, replaced는 양식의 안내 글을 지우고 초안을 넣은 칸 이름 */
    record FileRow(int no, String name, boolean ready, String message, int filled, List<String> replaced) {
    }

    /** 어느 파일에도 채우지 못한 칸. why는 NO_VALUE(적은 값이 없음)나 NO_SPOT(값은 있는데 자리를 못 찾음) */
    record FileField(String fieldId, String form, String label, String why) {
    }

    /** status가 DONE(승인함)일 때만 받을 수 있다. retry는 자리 찾기에 실패해서 다시 부르면 될 수도 있을 때 true */
    record FileList(String status, List<FileRow> files, List<FileField> left, boolean retry) {
    }

    /** 상세. 양식을 올리기 전이면 form, 저장하기 전이면 answers가 null. profile은 아직 적지 않은 칸에 미리 넣어 줄 값, drafts는 최근 것부터, chat은 초안을 고치며 주고받은 말(없으면 null) */
    record ThreadDetail(Long threadId, String itemId, String threadType, String title, String status,
                        OffsetDateTime createdAt, OffsetDateTime updatedAt, JsonNode form, JsonNode answers,
                        Map<String, String> profile, List<JsonNode> drafts, JsonNode chat) {
        static ThreadDetail from(DocThread t, JsonNode form, JsonNode answers, Map<String, String> profile, List<JsonNode> drafts,
                                 JsonNode chat) {
            return new ThreadDetail(t.getThreadId(), t.getItemId(), t.getThreadType(), t.getTitle(), t.getStatus(),
                    t.getCreatedAt(), t.getUpdatedAt(), form, answers, profile, drafts, chat);
        }
    }
}
