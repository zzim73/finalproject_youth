package com.youth.backend.thread;

import com.youth.backend.thread.ThreadDtos.AnswersRequest;
import com.youth.backend.thread.ThreadDtos.AnswersSaved;
import com.youth.backend.thread.ThreadDtos.ConfirmRequest;
import com.youth.backend.thread.ThreadDtos.Confirmed;
import com.youth.backend.thread.ThreadDtos.FileList;
import com.youth.backend.thread.ThreadDtos.OpenRequest;
import com.youth.backend.thread.ThreadDtos.OpenResponse;
import com.youth.backend.thread.ThreadDtos.ThreadDetail;
import com.youth.backend.thread.ThreadDtos.ThreadList;
import com.youth.backend.thread.ThreadDtos.WriteRequest;
import com.youth.backend.thread.ThreadDtos.WriteResult;
import jakarta.servlet.http.HttpServletResponse;
import jakarta.validation.Valid;
import org.springframework.http.ContentDisposition;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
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

import java.nio.charset.StandardCharsets;
import java.util.List;

/** 창구: 문서 작성 스레드 (로그인한 사람만). 회원 번호는 세션에서만 꺼낸다 */
@RestController
@RequestMapping("/api/threads")
public class ThreadController {
    private final ThreadService threads;
    private final ThreadFormService forms;
    private final ThreadAnswerService answers;
    private final ThreadDraftService drafts;
    private final ThreadFileService files;
    private final ThreadSpotService spots;

    public ThreadController(ThreadService threads, ThreadFormService forms, ThreadAnswerService answers, ThreadDraftService drafts,
                            ThreadFileService files, ThreadSpotService spots) {
        this.threads = threads;
        this.forms = forms;
        this.answers = answers;
        this.drafts = drafts;
        this.files = files;
        this.spots = spots;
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

    /** 양식 올리기(SSE). Accept: text/event-stream이면 진행 단계를 흘려보낸다 */
    @PostMapping(value = "/{id:\\d{1,18}}/form", produces = MediaType.TEXT_EVENT_STREAM_VALUE)
    void uploadStream(@AuthenticationPrincipal Long userId, @PathVariable Long id,
                      @RequestParam(required = false) List<MultipartFile> files, HttpServletResponse screen) {
        forms.uploadStream(userId, id, files, screen);
    }

    /** 임시저장: 신청 유형과 적은 값을 통째로 바꿔 저장한다 */
    @PutMapping("/{id:\\d{1,18}}/answers")
    AnswersSaved save(@AuthenticationPrincipal Long userId, @PathVariable Long id, @Valid @RequestBody AnswersRequest request) {
        return answers.save(userId, id, request);
    }

    /** 서술 칸에 필요한 질문 만들기. 이미 질문이 있는 칸은 그대로 둔다 */
    @PostMapping("/{id:\\d{1,18}}/questions")
    WriteResult questions(@AuthenticationPrincipal Long userId, @PathVariable Long id, @Valid @RequestBody WriteRequest request) {
        return drafts.questions(userId, id, request.updatedAt());
    }

    /** 저장된 답으로 초안 쓰기. 답이 부족하면 초안 대신 추가 질문이 온다 (한 번만). baseVersion이 있으면 그 글로 돌아가고, instruction이 있으면 말한 칸만 고친다 */
    @PostMapping("/{id:\\d{1,18}}/drafts")
    WriteResult draft(@AuthenticationPrincipal Long userId, @PathVariable Long id, @Valid @RequestBody WriteRequest request) {
        if (request.instruction() != null) return drafts.revise(userId, id, request);
        return request.baseVersion() == null ? drafts.write(userId, id, request.updatedAt())
                : drafts.restore(userId, id, request.updatedAt(), request.baseVersion());
    }

    /** 초안 쓰기·채팅 수정·돌아가기(SSE). Accept: text/event-stream이면 단계와 글자 조각을 흘려보낸다 */
    @PostMapping(value = "/{id:\\d{1,18}}/drafts", produces = MediaType.TEXT_EVENT_STREAM_VALUE)
    void draftStream(@AuthenticationPrincipal Long userId, @PathVariable Long id,
                     @RequestBody WriteRequest request, HttpServletResponse screen) {
        drafts.draftStream(userId, id, request, screen);
    }

    /** 승인하고 저장 완료로 바꾸기. 신청과 제출은 하지 않는다 */
    @PostMapping("/{id:\\d{1,18}}/confirm")
    Confirmed confirm(@AuthenticationPrincipal Long userId, @PathVariable Long id, @Valid @RequestBody ConfirmRequest request) {
        Confirmed done = answers.confirm(userId, id, request.updatedAt());
        spots.start(userId, id); // 서술 칸이 없거나 초안 때 못 찾은 양식. 승인은 기다리지 않는다
        return done;
    }

    /** 올린 양식마다 채워서 받을 수 있는지와 못 채운 칸 */
    @GetMapping("/{id:\\d{1,18}}/files")
    FileList files(@AuthenticationPrincipal Long userId, @PathVariable Long id) {
        return files.list(userId, id);
    }

    /** 값과 초안을 채운 HWPX 받기. 승인한 뒤에만 된다. no는 올린 순서(1부터) */
    @GetMapping("/{id:\\d{1,18}}/files/{no:\\d{1,2}}")
    ResponseEntity<byte[]> file(@AuthenticationPrincipal Long userId, @PathVariable Long id, @PathVariable int no) {
        var file = files.download(userId, id, no);
        return ResponseEntity.ok().contentType(MediaType.parseMediaType("application/hwp+zip"))
                .header(HttpHeaders.CONTENT_DISPOSITION, ContentDisposition.attachment().filename(file.name(), StandardCharsets.UTF_8).build().toString())
                .body(file.file());
    }
}
