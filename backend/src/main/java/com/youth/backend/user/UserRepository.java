package com.youth.backend.user;

import org.springframework.data.jpa.repository.JpaRepository;

import java.util.Optional;

/** users 표 꺼내기·넣기. 저장(save)·번호로 찾기(findById) 등은 JpaRepository 가 이미 갖고 있다 */
public interface UserRepository extends JpaRepository<User, Long> {

    Optional<User> findByEmail(String email); // 로그인할 때

    boolean existsByEmail(String email); // 가입할 때 이메일 중복 확인

}
