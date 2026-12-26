package com.youth.backend.thread;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.util.Collection;
import java.util.List;
import java.util.Optional;

/** 심부름꾼: thread_doc 표에서 꺼내고 넣기. 부르기 전에 내 스레드인지 먼저 확인해야 한다 */
interface ThreadDocRepository extends JpaRepository<ThreadDoc, Long> {

    Optional<ThreadDoc> findFirstByThreadIdAndDocTypeOrderByDocIdDesc(Long threadId, String docType);

    Optional<ThreadDoc> findFirstByThreadIdAndDocTypeAndVersion(Long threadId, String docType, int version);

    /** 초안 목록. 최근에 쓴 것부터 */
    List<ThreadDoc> findByThreadIdAndDocTypeOrderByDocIdDesc(Long threadId, String docType);

    @Modifying
    @Query("delete from ThreadDoc d where d.threadId = :threadId and d.docType in :types")
    void deleteTypes(@Param("threadId") Long threadId, @Param("types") Collection<String> types);
}
