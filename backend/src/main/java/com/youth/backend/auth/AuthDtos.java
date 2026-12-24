package com.youth.backend.auth;

import jakarta.validation.constraints.Email;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

/** 회원가입·로그인에서 주고받는 모양 (필드 이름은 팀 API 문서) */
public final class AuthDtos {
    private AuthDtos() {}

    // 한글을 막는 이유: BCrypt는 72바이트까지만 받는데 한글은 한 글자가 3바이트
    static final String PASSWORD_RULE = "(?:"
            + "(?=.*[a-z])(?=.*[A-Z])(?=.*[0-9])"             // 소문자 + 대문자 + 숫자
            + "|(?=.*[a-z])(?=.*[A-Z])(?=.*[^a-zA-Z0-9])"     // 소문자 + 대문자 + 특수문자
            + "|(?=.*[a-z])(?=.*[0-9])(?=.*[^a-zA-Z0-9])"     // 소문자 + 숫자 + 특수문자
            + "|(?=.*[A-Z])(?=.*[0-9])(?=.*[^a-zA-Z0-9])"     // 대문자 + 숫자 + 특수문자
            + ")[!-~]{8,72}";                                 // 영어·숫자·특수문자만 8~72자 (띄어쓰기 안 됨)

    public record SignupRequest(
            @NotBlank(message = "이메일을 입력해 주세요.") @Email(message = "이메일 형식이 아니에요.") @Size(max = 255) String email,
            @NotNull(message = "비밀번호를 입력해 주세요.") @Pattern(regexp = PASSWORD_RULE, message = "비밀번호는 영어 대문자·소문자·숫자·특수문자 중 3가지 이상을 섞어 8자 이상으로 정해 주세요.") String password,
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
