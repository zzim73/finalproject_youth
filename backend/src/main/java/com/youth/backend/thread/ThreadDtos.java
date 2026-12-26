package com.youth.backend.thread;

import jakarta.validation.constraints.NotBlank;
import tools.jackson.databind.JsonNode;

import java.time.OffsetDateTime;
import java.util.List;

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

    /** 상세. form은 양식을 올리기 전이면 null이고, 입력값·초안은 5단계에서 더한다 */
    record ThreadDetail(Long threadId, String itemId, String threadType, String title, String status,
                        OffsetDateTime createdAt, OffsetDateTime updatedAt, JsonNode form) {
        static ThreadDetail from(DocThread t, JsonNode form) {
            return new ThreadDetail(t.getThreadId(), t.getItemId(), t.getThreadType(), t.getTitle(), t.getStatus(),
                    t.getCreatedAt(), t.getUpdatedAt(), form);
        }
    }
}
