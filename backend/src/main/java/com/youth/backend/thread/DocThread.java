package com.youth.backend.thread;

import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

import java.time.OffsetDateTime;

/** DB thread 표의 한 줄 = 문서 작성 스레드 하나. Java에 이미 Thread가 있어서 이름을 다르게 지었다 */
@Entity
@Table(name = "thread")
public class DocThread {
    private static final int TITLE_MAX = 100; // thread.title 칸의 길이

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long threadId;

    private Long userId;
    private String itemId;     // 처음 고른 단지. 같은 공고의 다른 단지도 이 스레드를 함께 쓴다
    private String threadType; // HOUSING
    private String title;
    private String status = "OPEN"; // OPEN 작성 중 / DONE 저장 완료
    private OffsetDateTime createdAt = OffsetDateTime.now();
    private OffsetDateTime updatedAt = createdAt;

    protected DocThread() { // JPA가 DB에서 읽어 올 때 쓰는 빈 생성자
    }

    DocThread(Long userId, String itemId, String threadType, String title) {
        this.userId = userId;
        this.itemId = itemId;
        this.threadType = threadType;
        this.title = title.length() <= TITLE_MAX ? title : title.substring(0, TITLE_MAX - 1) + "…";
    }

    /** 내용이 바뀌었을 때: 목록에서 맨 위로 온다 */
    void touch() {
        this.updatedAt = OffsetDateTime.now();
    }

    public Long getThreadId() { return threadId; }
    public Long getUserId() { return userId; }
    public String getItemId() { return itemId; }
    public String getThreadType() { return threadType; }
    public String getTitle() { return title; }
    public String getStatus() { return status; }
    public OffsetDateTime getCreatedAt() { return createdAt; }
    public OffsetDateTime getUpdatedAt() { return updatedAt; }
}
