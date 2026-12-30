package com.youth.backend.assistant;

import com.youth.backend.assistant.AssistantDtos.AiRequest;
import com.youth.backend.assistant.AssistantDtos.BenefitCheck;
import com.youth.backend.assistant.AssistantDtos.BenefitItem;
import com.youth.backend.assistant.AssistantDtos.MessageRequest;
import com.youth.backend.assistant.BenefitRepository.Row;
import com.youth.backend.eligibility.ConditionResult;
import com.youth.backend.eligibility.ConditionType;
import com.youth.backend.eligibility.Eligibility;
import com.youth.backend.eligibility.EligibilityService;
import com.youth.backend.profile.ProfileDto;
import com.youth.backend.profile.ProfileService;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.stereotype.Service;
import org.springframework.web.util.HtmlUtils;

import java.time.LocalDate;
import java.time.ZoneId;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.Function;
import java.util.stream.Collectors;

/** 실무자: 내 프로필로 비서 대화와 맞는 지원금 목록을 처리한다 */
@Service
public class AssistantService {
    private static final ZoneId KOREA = ZoneId.of("Asia/Seoul");
    private static final String POLICY_PREFIX = "policy:";
    private static final Set<String> STUDENTS = Set.of("고교 재학", "고졸 예정", "대학 재학", "대졸 예정", "석·박사");
    private static final Set<String> OWNERS = Set.of("(예비)창업자", "자영업자", "영농종사자");
    private static final int SUPPORT_MAX = 300;
    private static final int EVIDENCE_MAX = 200;

    private final ProfileService profiles;
    private final AiClient ai;
    private final BenefitRepository benefits;
    private final EligibilityService eligibility;

    public AssistantService(ProfileService profiles, AiClient ai, BenefitRepository benefits, EligibilityService eligibility) {
        this.profiles = profiles;
        this.ai = ai;
        this.benefits = benefits;
        this.eligibility = eligibility;
    }

    void talk(Long userId, MessageRequest request, HttpServletResponse screen) {
        ai.assistant(new AiRequest(request.message(), profiles.get(userId), request.policyNo(), request.want()), screen);
    }

    List<BenefitItem> benefits(Long userId) {
        ProfileDto profile = profiles.get(userId);
        List<Row> rows = benefits.findOpenCashPolicies(LocalDate.now(KOREA)).stream()
                .filter(r -> isFor(r.payTo(), profile)).toList();
        if (rows.isEmpty()) return List.of();

        List<String> interests = profile.interests() == null ? List.of() : profile.interests();
        List<Row> ordered = rows.stream()
                .sorted(Comparator.comparing(r -> !matchesInterest(groupOf(r.lclsf()), interests)))
                .toList();
        Map<String, Row> byId = ordered.stream().collect(Collectors.toMap(Row::itemId, Function.identity()));

        return eligibility.judge(ordered.stream().map(Row::itemId).toList(), profile).stream()
                .filter(e -> e.result() != ConditionResult.NOT_MET)
                .map(e -> toBenefitItem(byId.get(e.itemId()), e))
                .toList();
    }

    private static BenefitItem toBenefitItem(Row row, Eligibility judged) {
        String policyNo = row.itemId().startsWith(POLICY_PREFIX)
                ? row.itemId().substring(POLICY_PREFIX.length()) : row.itemId();
        String support = cut(row.support(), SUPPORT_MAX);
        if (support == null) support = cut(row.summary(), SUPPORT_MAX);
        List<BenefitCheck> checks = judged.checks().stream()
                .filter(c -> c.result() == ConditionResult.NEEDS_CHECK)
                .map(c -> new BenefitCheck(c.condition(), c.reason(), cut(c.evidence(), EVIDENCE_MAX)))
                .toList();
        return new BenefitItem(policyNo, row.title(), row.org(), groupOf(row.lclsf()), row.amount(), support,
                judged.result() == ConditionResult.MET, isSpecial(row.payTo(), judged), row.periodKnown(), checks,
                cut(row.docs(), SUPPORT_MAX), cut(row.how(), SUPPORT_MAX), row.docStatus());
    }

    /** 학생이나 사업자만 받는 돈은 해당하는 사람에게만 보여 준다. 프로필에 안 적었으면 모르니까 남긴다 */
    private static boolean isFor(String payTo, ProfileDto me) {
        return switch (payTo) {
            case "학생" -> me.schoolStatus() == null || STUDENTS.contains(me.schoolStatus());
            case "사업자" -> me.jobStatus() == null || OWNERS.contains(me.jobStatus());
            default -> true;
        };
    }

    /** 자립준비청년처럼 프로필에서 안 묻는 상황이다. 특별 조건이나 병역이 맞는 것으로 나온 사람에게는 보통 지원금처럼 보여 준다 */
    private static boolean isSpecial(String payTo, Eligibility judged) {
        return "특별".equals(payTo) && judged.checks().stream()
                .noneMatch(c -> c.condition() == ConditionType.SPECIAL && c.result() == ConditionResult.MET);
    }

    /** 대분류 첫 값에 반각 점('･')이 섞일 수 있어 포함하는 낱말로 묶는다 */
    private static String groupOf(String lclsf) {
        if (lclsf == null) return "기타";
        if (lclsf.contains("일자리")) return "일자리";
        if (lclsf.contains("주거")) return "주거";
        if (lclsf.contains("교육")) return "교육·훈련";
        if (lclsf.contains("금융") || lclsf.contains("복지")) return "금융·복지·문화";
        if (lclsf.contains("참여")) return "참여·교류";
        return "기타";
    }

    private static boolean matchesInterest(String group, List<String> interests) {
        return interests.stream().anyMatch(group::contains);
    }

    private static String cut(String text, int max) {
        if (text == null) return null;
        String stripped = HtmlUtils.htmlUnescape(text).strip(); // 원본에 &middot; 같은 글자가 섞여 있다
        if (stripped.isEmpty()) return null;
        // 글자 수로 세서 자른다. 이모지는 두 칸이라 length로 자르면 반쪽이 남아 답 전체가 오류 난다
        return stripped.codePointCount(0, stripped.length()) <= max ? stripped
                : stripped.substring(0, stripped.offsetByCodePoints(0, max - 1)) + "…";
    }
}
