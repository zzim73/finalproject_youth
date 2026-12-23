package com.youth.backend.common;

/** 서비스 코드에서 throw new ApiException(ErrorCode.LOGIN_FAILED) 처럼 던지면 약속된 모양으로 답한다 */
public class ApiException extends RuntimeException {
    public final ErrorCode code;

    public ApiException(ErrorCode code) {
        this(code, code.message);
    }

    public ApiException(ErrorCode code, String message) {
        super(message);
        this.code = code;
    }
}
