package com.youth.backend.auth;

import jakarta.validation.constraints.Email;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

/** 회원가입·로그인에서 주고받는 모양 (필드 이름은 팀 API 문서) */
public final class AuthDtos {
    private AuthDtos() {}

    public record SignupRequest(
            @NotBlank(message = "이메일을 입력해 주세요.") @Email(message = "이메일 형식이 아니에요.") @Size(max = 255) String email,
            // BCrypt는 72바이트까지만 써서 그 위는 막음
            @NotBlank(message = "비밀번호를 입력해 주세요.") @Size(min = 8, max = 72, message = "비밀번호는 8~72자로 정해 주세요.") String password,
            @NotBlank(message = "닉네임을 입력해 주세요.") @Size(max = 50, message = "닉네임은 50자까지예요.") String nickname) {
    }

    public record LoginRequest(
            @NotBlank(message = "이메일을 입력해 주세요.") String email,
            @NotBlank(message = "비밀번호를 입력해 주세요.") String password) {
    }

    /** 로그인·회원가입 답장: 회원 번호, 닉네임 */
    public record LoginResponse(Long userId, String nickname) {
    }

    /** 내 정보 답장: 회원 번호, 닉네임, 이메일, 프로필 유무 */
    public record MeResponse(Long userId, String nickname, String email, boolean hasProfile) {
    }
}
