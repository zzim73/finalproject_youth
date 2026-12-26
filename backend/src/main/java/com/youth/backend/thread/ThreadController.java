package com.youth.backend.thread;

import com.youth.backend.thread.ThreadDtos.AnswersRequest;
import com.youth.backend.thread.ThreadDtos.AnswersSaved;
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
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.multipart.MultipartFile;
import tools.jackson.databind.JsonNode;

import java.util.List;

/** 창구: 문서 작성 스레드 (로그인한 사람만). 회원 번호는 세션에서만 꺼낸다 */
@RestController
@RequestMapping("/api/threads")
public class ThreadController {
    private final ThreadService threads;
    private final ThreadFormService forms;
    private final ThreadAnswerService answers;

    public ThreadController(ThreadService threads, ThreadFormService forms, ThreadAnswerService answers) {
        this.threads = threads;
        this.forms = forms;
        this.answers = answers;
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

    /** 양식 올리기. 읽어 낸 항목과 필요 서류를 돌려준다. 다시 올리면 예전 결과와 답, 초안은 지워진다 */
    @PostMapping("/{id:\\d{1,18}}/form")
    JsonNode upload(@AuthenticationPrincipal Long userId, @PathVariable Long id,
                    @RequestParam(required = false) List<MultipartFile> files) {
        return forms.upload(userId, id, files);
    }

    /** 임시저장: 신청 유형과 적은 값을 통째로 바꿔 저장한다 */
    @PutMapping("/{id:\\d{1,18}}/answers")
    AnswersSaved save(@AuthenticationPrincipal Long userId, @PathVariable Long id, @Valid @RequestBody AnswersRequest request) {
        return answers.save(userId, id, request);
    }
}
