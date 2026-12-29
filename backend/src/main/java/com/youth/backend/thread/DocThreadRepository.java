package com.youth.backend.thread;

import org.springframework.data.domain.Pageable;
import org.springframework.data.domain.Slice;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.util.Optional;

/** 심부름꾼: thread 표에서 꺼내고 넣기. 남의 것이 섞이지 않게 꺼낼 때는 항상 회원 번호를 함께 받는다 */
interface DocThreadRepository extends JpaRepository<DocThread, Long> {

    Optional<DocThread> findByThreadIdAndUserId(Long threadId, Long userId);

    Slice<DocThread> findByUserIdOrderByUpdatedAtDescThreadIdDesc(Long userId, Pageable page);

    /** 이 회원의 줄을 잠근다. 두 번 눌러 동시에 온 요청은 앞의 것이 끝날 때까지 기다린다 (표에 중복을 막는 규칙이 없어서) */
    @Query(value = "select user_id from users where user_id = :userId for update", nativeQuery = true)
    Long lockUser(@Param("userId") Long userId);

    /** 같은 공고의 내 스레드. 공고 하나에 단지가 여러 개면 item도 여러 줄이라 공고 번호(pblanc_id)로 묶는다 */
    @Query(value = """
            select t.* from thread t
            where t.user_id = :userId and (t.item_id = :itemId
              or t.item_id in (select o.item_id from housing_rent o join housing_rent me on me.pblanc_id = o.pblanc_id where me.item_id = :itemId)
              or t.item_id in (select o.item_id from housing_sale o join housing_sale me on me.pblanc_id = o.pblanc_id where me.item_id = :itemId))
            order by t.thread_id limit 1""", nativeQuery = true)
    Optional<DocThread> findSameNotice(@Param("userId") Long userId, @Param("itemId") String itemId);
}
