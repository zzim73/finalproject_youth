package com.youth.backend.item;

import org.springframework.data.jpa.repository.JpaRepository;

/** 심부름꾼: item 표에서 공고 꺼내기. 번호로 찾기(findById)는 이미 들어 있다 */
public interface ItemRepository extends JpaRepository<Item, String> {
}
