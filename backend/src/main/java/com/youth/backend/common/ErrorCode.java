package com.youth.backend.common;

import org.springframework.http.HttpStatus;

/** 팀 API 약속 문서의 오류 표 그대로. 화면은 code로 구분하고 message를 그대로 보여 준다 */
public enum ErrorCode {
    INVALID_INPUT(HttpStatus.BAD_REQUEST, "입력값을 확인해 주세요."),
    LOGIN_REQUIRED(HttpStatus.UNAUTHORIZED, "로그인이 필요해요."),
    LOGIN_FAILED(HttpStatus.UNAUTHORIZED, "이메일이나 비밀번호가 맞지 않아요."),
    CSRF_FAILED(HttpStatus.FORBIDDEN, "보안 확인에 실패했어요. 새로고침 후 다시 시도해 주세요."),
    NOT_FOUND(HttpStatus.NOT_FOUND, "찾을 수 없어요."),
    EMAIL_TAKEN(HttpStatus.CONFLICT, "이미 가입된 이메일이에요."), // 문서에 없음: 회원가입용으로 추가
    VERSION_CONFLICT(HttpStatus.CONFLICT, "다른 곳에서 먼저 수정됐어요. 새로고침해 주세요."),
    ALREADY_RUNNING(HttpStatus.CONFLICT, "아직 만드는 중이에요. 잠시 기다려 주세요."),
    FILE_TOO_LARGE(HttpStatus.CONTENT_TOO_LARGE, "파일은 10MB까지 올릴 수 있어요."),
    UNSUPPORTED_FILE(HttpStatus.UNSUPPORTED_MEDIA_TYPE, "지원하지 않는 파일 형식이에요."),
    RATE_LIMITED(HttpStatus.TOO_MANY_REQUESTS, "요청이 너무 많아요. 잠시 후 다시 시도해 주세요."),
    AI_FAILED(HttpStatus.BAD_GATEWAY, "AI 응답에 실패했어요."),
    AI_TIMEOUT(HttpStatus.GATEWAY_TIMEOUT, "AI 응답이 너무 늦어요."),
    INTERNAL_ERROR(HttpStatus.INTERNAL_SERVER_ERROR, "서버 오류가 났어요."); // 문서에 없음: 예상 못 한 오류용

    public final HttpStatus status;
    public final String message;

    ErrorCode(HttpStatus status, String message) {
        this.status = status;
        this.message = message;
    }
}
