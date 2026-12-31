package com.youth.backend.thread;

import com.youth.backend.common.ApiException;
import com.youth.backend.common.ErrorCode;
import com.youth.backend.item.Item;
import com.youth.backend.item.ItemRepository;
import com.youth.backend.thread.ThreadDtos.OpenRequest;
import com.youth.backend.thread.ThreadDtos.OpenResponse;
import com.youth.backend.thread.ThreadDtos.ThreadDetail;
import com.youth.backend.thread.ThreadDtos.ThreadList;
import com.youth.backend.thread.ThreadDtos.ThreadRow;
import org.springframework.data.domain.PageRequest;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import tools.jackson.databind.json.JsonMapper;

/** 실무자: 스레드 열기, 내 목록, 내 스레드 상세 */
@Service
public class ThreadService {
    private static final String HOUSING = "HOUSING", POLICY = "POLICY";
    private static final int MAX_SIZE = 50;

    private final DocThreadRepository threads;
    private final ItemRepository items;
    private final ThreadDocRepository docs;
    private final ThreadAnswerService answers;
    private final ThreadDraftService drafts;
    private final JsonMapper json;

    public ThreadService(DocThreadRepository threads, ItemRepository items, ThreadDocRepository docs,
                         ThreadAnswerService answers, ThreadDraftService drafts, JsonMapper json) {
        this.threads = threads;
        this.items = items;
        this.docs = docs;
        this.answers = answers;
        this.drafts = drafts;
        this.json = json;
    }

    record Opened(OpenResponse thread, boolean created) {
    }

    /** 같은 공고의 내 스레드가 있으면 그것을, 없으면 새로 만들어 연다 */
    @Transactional
    Opened open(Long userId, OpenRequest request) {
        Item item = items.findById(request.itemId()).orElseThrow(() -> new ApiException(ErrorCode.NOT_FOUND));
        String type = typeOf(item);
        if (!type.equals(request.threadType())) throw new ApiException(ErrorCode.INVALID_INPUT, "공고와 문서 종류가 맞지 않아요.");

        threads.lockUser(userId);
        return threads.findSameNotice(userId, item.getItemId())
                .map(t -> new Opened(new OpenResponse(t.getThreadId(), t.getStatus()), false))
                .orElseGet(() -> {
                    DocThread t = threads.save(new DocThread(userId, item.getItemId(), type, item.getTitle()));
                    return new Opened(new OpenResponse(t.getThreadId(), t.getStatus()), true);
                });
    }

    /** 최근에 고친 순서. cursor는 다음 쪽 번호 */
    ThreadList list(Long userId, String cursor, String size) {
        var page = threads.findByUserIdOrderByUpdatedAtDescThreadIdDesc(userId,
                PageRequest.of(number(cursor), Math.clamp(number(size), 1, MAX_SIZE)));
        return new ThreadList(page.map(ThreadRow::from).getContent(), page.hasNext() ? String.valueOf(page.getNumber() + 1) : null);
    }

    /** 남의 스레드도 없는 것과 똑같이 답한다. 그 번호가 있다는 것도 알려 주지 않으려고 */
    ThreadDetail get(Long userId, Long threadId) {
        DocThread thread = threads.findByThreadIdAndUserId(threadId, userId).orElseThrow(() -> new ApiException(ErrorCode.NOT_FOUND));
        var form = docs.findFirstByThreadIdAndDocTypeOrderByDocIdDesc(threadId, ThreadDoc.FORM)
                .map(d -> json.readTree(d.getContent())).orElse(null);
        return ThreadDetail.from(thread, form, answers.saved(threadId), answers.fromProfile(userId, threadId), drafts.list(threadId), drafts.chat(threadId));
    }

    /** 공고의 출처로 정하는 문서 종류. 채용, 훈련, 문화행사는 아직 열지 않는다 */
    private static String typeOf(Item item) {
        return switch (item.getSource()) {
            case "housing_rent", "housing_sale" -> HOUSING;
            case "policy" -> POLICY;
            default -> throw new ApiException(ErrorCode.INVALID_INPUT, "지금은 주거 공고와 청년 정책만 문서를 만들 수 있어요.");
        };
    }

    private static int number(String text) {
        if (!text.matches("\\d{1,6}")) throw new ApiException(ErrorCode.INVALID_INPUT);
        return Integer.parseInt(text);
    }
}
