package com.youth.backend.common;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.ResponseEntity;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.servlet.resource.NoResourceFoundException;

import java.util.UUID;

/** 컨트롤러 어디서 오류가 나든 여기서 잡아 같은 모양으로 답한다 (로그인 전 401·403은 SecurityConfig가 따로 맞춤) */
@RestControllerAdvice
public class GlobalExceptionHandler {
    private static final Logger log = LoggerFactory.getLogger(GlobalExceptionHandler.class);

    @ExceptionHandler(ApiException.class)
    ResponseEntity<ErrorResponse> api(ApiException e) {
        return reply(e.code, e.getMessage());
    }

    @ExceptionHandler(MethodArgumentNotValidException.class) // @Valid 검사 실패: 첫 번째 칸의 안내문을 보여 줌
    ResponseEntity<ErrorResponse> invalid(MethodArgumentNotValidException e) {
        var field = e.getBindingResult().getFieldError();
        return reply(ErrorCode.INVALID_INPUT, field != null ? field.getDefaultMessage() : ErrorCode.INVALID_INPUT.message);
    }

    @ExceptionHandler(HttpMessageNotReadableException.class) // JSON 모양이 깨짐
    ResponseEntity<ErrorResponse> unreadable(HttpMessageNotReadableException e) {
        return reply(ErrorCode.INVALID_INPUT, ErrorCode.INVALID_INPUT.message);
    }

    @ExceptionHandler(NoResourceFoundException.class) // 없는 주소
    ResponseEntity<ErrorResponse> noPath(NoResourceFoundException e) {
        return reply(ErrorCode.NOT_FOUND, ErrorCode.NOT_FOUND.message);
    }

    @ExceptionHandler(Exception.class) // 예상 못 한 오류: 속 내용은 로그에만, 화면엔 일반 문구
    ResponseEntity<ErrorResponse> unknown(Exception e) {
        String id = newId();
        log.error("requestId={}", id, e);
        return ResponseEntity.status(ErrorCode.INTERNAL_ERROR.status)
                .body(new ErrorResponse(ErrorCode.INTERNAL_ERROR.name(), ErrorCode.INTERNAL_ERROR.message, id));
    }

    public static ResponseEntity<ErrorResponse> reply(ErrorCode code, String message) {
        return ResponseEntity.status(code.status).body(body(code, message));
    }

    /** 답장 내용 + 기록장 한 줄. 경비원(SecurityConfig)도 같이 쓴다 */
    public static ErrorResponse body(ErrorCode code, String message) {
        String id = newId();
        log.warn("requestId={} code={} message={}", id, code, message); // 사용자 쪽 실수라 warn
        return new ErrorResponse(code.name(), message, id);
    }

    static String newId() {
        return UUID.randomUUID().toString().substring(0, 8);
    }
}
