package com.youth.backend.thread;

import com.youth.backend.thread.ThreadDtos.OpenRequest;
import com.youth.backend.thread.ThreadDtos.OpenResponse;
import com.youth.backend.thread.ThreadDtos.ThreadDetail;
import com.youth.backend.thread.ThreadDtos.ThreadList;
import jakarta.validation.Valid;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

/** 창구: 문서 작성 스레드 (로그인한 사람만). 회원 번호는 세션에서만 꺼낸다 */
@RestController
@RequestMapping("/api/threads")
public class ThreadController {
    private final ThreadService threads;

    public ThreadController(ThreadService threads) {
        this.threads = threads;
    }

    /** 새로 만들면 201, 이미 있던 스레드를 열면 200 */
    @PostMapping
    ResponseEntity<OpenResponse> open(@AuthenticationPrincipal Long userId, @Valid @RequestBody OpenRequest request) {
        var opened = threads.open(userId, request);
        return ResponseEntity.status(opened.created() ? HttpStatus.CREATED : HttpStatus.OK).body(opened.thread());
    }

    @GetMapping
    ThreadList list(@AuthenticationPrincipal Long userId, @RequestParam(defaultValue = "0") String cursor,
                    @RequestParam(defaultValue = "20") String size) {
        return threads.list(userId, cursor, size);
    }

    @GetMapping("/{id:\\d{1,18}}") // 숫자가 아니면 없는 주소(404)
    ThreadDetail get(@AuthenticationPrincipal Long userId, @PathVariable Long id) {
        return threads.get(userId, id);
    }
}
