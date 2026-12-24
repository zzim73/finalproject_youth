package com.youth.backend.profile;

import jakarta.validation.Valid;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/** 창구: 내 프로필 보기·저장. 회원 번호는 손목밴드(세션)에서만 꺼내니 남의 프로필은 볼 수 없다 */
@RestController
@RequestMapping("/api/me/profile")
public class ProfileController {
    private final ProfileService profiles;

    public ProfileController(ProfileService profiles) {
        this.profiles = profiles;
    }

    @GetMapping
    public ProfileDto get(@AuthenticationPrincipal Long userId) {
        return profiles.get(userId);
    }

    @PutMapping
    public ProfileDto save(@AuthenticationPrincipal Long userId, @Valid @RequestBody ProfileDto dto) {
        return profiles.save(userId, dto);
    }
}
