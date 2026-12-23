package com.youth.backend.common;

/** 오류 답장 모양: { "code": "...", "message": "...", "requestId": "..." } */
public record ErrorResponse(String code, String message, String requestId) {
}
