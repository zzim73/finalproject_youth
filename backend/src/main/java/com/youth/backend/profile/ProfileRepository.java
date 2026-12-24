package com.youth.backend.profile;

import org.springframework.data.jpa.repository.JpaRepository;

/** 심부름꾼: user_profile 표에서 꺼내고 넣기 */
public interface ProfileRepository extends JpaRepository<UserProfile, Long> {
}
