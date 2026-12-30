package com.youth.backend.thread;

import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

import java.time.OffsetDateTime;

/** DB thread_doc 표의 한 줄 = 스레드에 딸린 내용 하나. 무엇인지는 docType으로 나눈다 */
@Entity
@Table(name = "thread_doc")
class ThreadDoc {
    static final String FORM = "FORM";       // 양식에서 읽어 낸 항목과 필요 서류. 스레드마다 하나
    static final String ANSWERS = "ANSWERS"; // 사용자가 적은 값. 스레드마다 하나
    static final String DRAFT = "DRAFT";     // 초안. version을 올리며 쌓는다
    static final String CHAT = "CHAT";       // 초안을 고치며 주고받은 말. 스레드마다 하나
    static final String SPOTS = "SPOTS";     // 양식 파일에서 칸마다 써넣을 자리. 값은 넣지 않는다. 스레드마다 하나

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long docId;

    private Long threadId;
    private int version;
    private String docType;
    private String content; // JSON 글자
    private String fileUrl; // 원본을 둔 폴더. 화면에는 보내지 않는다
    private OffsetDateTime createdAt = OffsetDateTime.now();

    protected ThreadDoc() { // JPA가 DB에서 읽어 올 때 쓰는 빈 생성자
    }

    ThreadDoc(Long threadId, String docType, int version, String content, String fileUrl) {
        this.threadId = threadId;
        this.docType = docType;
        this.version = version;
        this.content = content;
        this.fileUrl = fileUrl;
    }

    void rewrite(String content) {
        this.content = content;
    }

    Long getDocId() { return docId; }
    int getVersion() { return version; }
    String getContent() { return content; }
    String getFileUrl() { return fileUrl; }
    OffsetDateTime getCreatedAt() { return createdAt; }
}
