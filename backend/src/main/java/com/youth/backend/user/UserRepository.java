package com.youth.backend.user;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.util.Optional;

/** users 표 꺼내기·넣기. 저장(save)·번호로 찾기(findById) 등은 JpaRepository 가 이미 갖고 있다 */
public interface UserRepository extends JpaRepository<User, Long> {

    Optional<User> findByEmail(String email); // 로그인할 때

    boolean existsByEmail(String email); // 가입할 때 이메일 중복 확인

    @Query(value = "select exists(select 1 from user_profile where user_id = :id)", nativeQuery = true)
    boolean hasProfile(@Param("id") Long userId); // 내 정보의 "프로필 유무"
}
