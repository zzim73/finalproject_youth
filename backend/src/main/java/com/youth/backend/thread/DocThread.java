package com.youth.backend.thread;

import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

import java.time.OffsetDateTime;
import java.time.temporal.ChronoUnit;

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
    private String threadType; // HOUSING 주거 공고 / POLICY 청년 정책
    private String title;
    private String status = "OPEN"; // OPEN 작성 중 / DONE 저장 완료
    private OffsetDateTime createdAt = OffsetDateTime.now().truncatedTo(ChronoUnit.MICROS);
    private OffsetDateTime updatedAt = createdAt;

    protected DocThread() { // JPA가 DB에서 읽어 올 때 쓰는 빈 생성자
    }

    DocThread(Long userId, String itemId, String threadType, String title) {
        this.userId = userId;
        this.itemId = itemId;
        this.threadType = threadType;
        this.title = title.length() <= TITLE_MAX ? title : title.substring(0, TITLE_MAX - 1) + "…";
    }

    /** 내용이 바뀌었을 때: 목록에서 맨 위로 오고, 저장 완료였으면 작성 중으로 돌아간다 */
    void touch() {
        // DB는 백만분의 1초까지만 저장한다. 맞춰 두지 않으면 다음 저장 때 다른 시각으로 보인다
        this.updatedAt = OffsetDateTime.now().truncatedTo(ChronoUnit.MICROS);
        this.status = "OPEN";
    }

    /** 사용자가 승인했을 때 */
    void finish() {
        touch();
        this.status = "DONE";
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
