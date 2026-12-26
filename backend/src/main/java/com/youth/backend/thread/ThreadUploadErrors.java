package com.youth.backend.thread;

import com.youth.backend.common.ErrorCode;
import com.youth.backend.common.ErrorResponse;
import com.youth.backend.common.GlobalExceptionHandler;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.http.ResponseEntity;
import org.springframework.util.unit.DataSize;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.multipart.MaxUploadSizeExceededException;

/** 파일이 너무 클 때의 안내. 창구에 닿기 전에 나는 오류라, 공통 처리(서버 오류로 답함)보다 먼저 잡는다 */
@RestControllerAdvice
@Order(Ordered.HIGHEST_PRECEDENCE)
class ThreadUploadErrors {
    private final String message;

    ThreadUploadErrors(@Value("${spring.servlet.multipart.max-file-size:1MB}") DataSize file,
                       @Value("${spring.servlet.multipart.max-request-size:10MB}") DataSize total) {
        this.message = "파일은 하나에 %dMB, 모두 합쳐 %dMB까지 올릴 수 있어요.".formatted(file.toMegabytes(), total.toMegabytes());
    }

    @ExceptionHandler(MaxUploadSizeExceededException.class)
    ResponseEntity<ErrorResponse> tooLarge(MaxUploadSizeExceededException e) {
        return GlobalExceptionHandler.reply(ErrorCode.FILE_TOO_LARGE, message);
    }
}
