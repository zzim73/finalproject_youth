package com.youth.backend.eligibility;

import com.youth.backend.profile.ProfileDto;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;

import java.time.LocalDate;
import java.util.List;

import static com.youth.backend.eligibility.ConditionResult.MET;
import static com.youth.backend.eligibility.ConditionResult.NEEDS_CHECK;
import static com.youth.backend.eligibility.ConditionResult.NOT_MET;
import static com.youth.backend.eligibility.ConditionResult.NO_LIMIT;
import static org.junit.jupiter.api.Assertions.assertEquals;

/** 규칙만 시험한다. DB도 Spring도 켜지 않아서 바로 끝난다 */
class EligibilityRulesTest {
    static final LocalDate TODAY = LocalDate.of(2026, 12, 23); // 평가 문항과 같은 기준 날짜
    static final List<String> ANY = List.of("제한없음");

    /** 아무 제한이 없는 정책에서 시험할 칸만 바꾼다 */
    static class Policy {
        String title = "시험 정책", org = "고용노동부", marital = "제한없음", incomeType = "제한없음", incomeText, support, extra, exclusion;
        Integer min, max;
        Long incomeMax;
        List<String> regions = List.of("전국"), jobs = ANY, schools = ANY, majors = ANY, specials = ANY;

        ItemConditions build() {
            return new ItemConditions("policy:test", "policy", title, org, min, max, regions, jobs, schools, majors, specials,
                    marital, incomeType, incomeMax, incomeText, null, support, extra, exclusion, null);
        }
    }

    /** 다 안 적은 프로필에서 시험할 칸만 채운다 */
    static class Me {
        LocalDate birth;
        String gender, sido, gu, marital, school, major, job, military;
        Long income;
        List<String> special;

        ProfileDto build() {
            return new ProfileDto(birth, gender, sido, gu, marital, school, null, major, job, null, null, income, military, special, null, null);
        }
    }

    static Me born(String date) {
        Me me = new Me();
        me.birth = LocalDate.parse(date);
        return me;
    }

    static Me living(String sido, String gu) {
        Me me = new Me();
        me.sido = sido;
        me.gu = gu;
        return me;
    }

    static ConditionCheck check(ConditionType type, Policy p, Me me) {
        return EligibilityRules.judge(p.build(), me.build(), TODAY).checks().stream()
                .filter(c -> c.condition() == type).findFirst().orElseThrow();
    }

    static void expect(ConditionResult result, Reason reason, ConditionCheck actual) {
        assertEquals(result, actual.result(), actual.toString());
        assertEquals(reason, actual.reason(), actual.toString());
    }

    @ParameterizedTest
    @CsvSource({
            "2007-12-23, MET",      // 오늘 만 19세가 됨
            "2007-12-24, NOT_MET",  // 내일 만 19세가 됨
            "1991-12-24, MET",      // 만 34세의 마지막 날
            "1991-12-23, NOT_MET"}) // 오늘 만 35세가 됨
    void 나이는_오늘_기준_만_나이로_양쪽_끝을_포함(String birth, ConditionResult expected) {
        Policy p = new Policy();
        p.min = 19;
        p.max = 34;
        assertEquals(expected, check(ConditionType.AGE, p, born(birth)).result());
    }

    @Test
    void 나이_제한_없음과_상한_없음() {
        Policy p = new Policy();
        expect(NO_LIMIT, Reason.NO_LIMIT, check(ConditionType.AGE, p, new Me()));
        p.min = 19;
        p.max = 999;
        expect(MET, Reason.MATCHED, check(ConditionType.AGE, p, born("1950-01-01")));
        expect(NEEDS_CHECK, Reason.PROFILE_EMPTY, check(ConditionType.AGE, p, new Me()));
    }

    @Test
    void 나이와_지역은_본문에_예외가_있어도_칸만_비교() { // 예외는 답변할 때 LLM이 본문에서 확인한다
        Policy p = new Policy();
        p.min = 18;
        p.max = 34;
        p.regions = List.of("서울 중랑구");
        p.support = "중랑구 거주 또는 활동 청년. 제대군인은 최대 3년까지 연장";
        Me me = born("1990-03-01"); // 36세
        me.military = "전역";
        me.sido = "서울";
        me.gu = "마포구";
        expect(NOT_MET, Reason.NOT_MATCHED, check(ConditionType.AGE, p, me));
        expect(NOT_MET, Reason.NOT_MATCHED, check(ConditionType.REGION, p, me));
    }

    @Test
    void 자녀_나이가_적힌_정책은_확인_필요() {
        Policy p = new Policy();
        p.max = 1;
        expect(NEEDS_CHECK, Reason.DIFFERENT_BASIS, check(ConditionType.AGE, p, born("1995-01-01")));
    }

    @Test
    void 지역은_시도와_구로_비교() {
        Policy p = new Policy();
        p.regions = List.of("서울 은평구", "서울 중구");
        expect(MET, Reason.MATCHED, check(ConditionType.REGION, p, living("서울", "중구")));
        expect(NOT_MET, Reason.NOT_MATCHED, check(ConditionType.REGION, p, living("서울", "마포구")));
        expect(NEEDS_CHECK, Reason.PROFILE_EMPTY, check(ConditionType.REGION, p, living("서울", null)));
        expect(NEEDS_CHECK, Reason.PROFILE_EMPTY, check(ConditionType.REGION, p, new Me()));

        p.regions = List.of("서울 전체", "광주·전남 전체", "인천 일부");
        expect(MET, Reason.MATCHED, check(ConditionType.REGION, p, living("서울", "마포구")));
        expect(MET, Reason.MATCHED, check(ConditionType.REGION, p, living("전남", null)));
        expect(NEEDS_CHECK, Reason.PROFILE_UNCLEAR, check(ConditionType.REGION, p, living("인천", null)));
        expect(NOT_MET, Reason.NOT_MATCHED, check(ConditionType.REGION, p, living("부산", null)));
    }

    @ParameterizedTest
    @CsvSource({
            "고용노동부, NO_LIMIT", "서울특별시 미래청년기획관, NO_LIMIT", "은평구, NO_LIMIT", "중구, NO_LIMIT",
            "의성군, NEEDS_CHECK", "세종특별자치시, NEEDS_CHECK", "경상북도 상주시, NEEDS_CHECK", "남동구, NEEDS_CHECK"})
    void 서울_밖_지자체가_전국으로_올린_정책은_확인_필요(String org, ConditionResult expected) {
        Policy p = new Policy();
        p.org = org;
        assertEquals(expected, check(ConditionType.REGION, p, living("서울", "마포구")).result());
    }

    @ParameterizedTest
    @CsvSource(delimiter = '|', value = {
            "미취업자|미취업자|MET", "재직자|미취업자|NOT_MET",
            "재직자,기타|미취업자|NEEDS_CHECK", "기타|미취업자|NEEDS_CHECK",
            "미취업자|단기근로자|NEEDS_CHECK", "미취업자|(예비)창업자|NEEDS_CHECK", "재직자|단기근로자|NOT_MET",
            "(예비)창업자|미취업자|NEEDS_CHECK", "(예비)창업자|재직자|NEEDS_CHECK", // 창업을 준비 중일 수 있음 (사용자 결정)
            "재직자|기타|NEEDS_CHECK", "재직자||NEEDS_CHECK", "제한없음||NO_LIMIT"})
    void 취업_상태(String allowed, String mine, ConditionResult expected) {
        Policy p = new Policy();
        p.jobs = List.of(allowed.split(","));
        Me me = new Me();
        me.job = mine;
        assertEquals(expected, check(ConditionType.JOB, p, me).result());
    }

    @ParameterizedTest
    @CsvSource(delimiter = '|', value = {
            "대학 재학,대졸 예정|대학 재학|MET", "대학 재학|고교 졸업|NOT_MET",
            "고교 졸업|대학 졸업|NEEDS_CHECK", "대학 재학,석·박사|대학 졸업|NOT_MET", "대학 재학,기타|고교 졸업|NEEDS_CHECK"})
    void 학력(String allowed, String mine, ConditionResult expected) {
        Policy p = new Policy();
        p.schools = List.of(allowed.split(","));
        Me me = new Me();
        me.school = mine;
        assertEquals(expected, check(ConditionType.SCHOOL, p, me).result());
    }

    @Test
    void 특화_분야의_여성과_군인은_성별과_병역으로() {
        Policy p = new Policy();
        Me me = new Me();
        me.special = List.of();
        p.specials = List.of("여성");
        expect(NEEDS_CHECK, Reason.PROFILE_EMPTY, check(ConditionType.SPECIAL, p, me));
        me.gender = "여성";
        expect(MET, Reason.MATCHED, check(ConditionType.SPECIAL, p, me));
        p.specials = List.of("군인");
        p.support = "복무 중인 병사";
        me.military = "전역";
        expect(NOT_MET, Reason.NOT_MATCHED, check(ConditionType.SPECIAL, p, me));
        me.military = "복무 중";
        expect(MET, Reason.MATCHED, check(ConditionType.SPECIAL, p, me));
        p.specials = List.of("장애인");
        p.support = "장애예술인의 첫 창작 지원";
        expect(NOT_MET, Reason.NOT_MATCHED, check(ConditionType.SPECIAL, p, me));
        p.specials = List.of("중소기업");
        expect(NEEDS_CHECK, Reason.PROFILE_UNCLEAR, check(ConditionType.SPECIAL, p, me));
        me.special = null;
        p.specials = List.of("장애인");
        expect(NEEDS_CHECK, Reason.PROFILE_EMPTY, check(ConditionType.SPECIAL, p, me));
    }

    @Test
    void 특화_분야가_본문의_조건이_아니면_확인_필요() {
        Policy p = new Policy();
        Me me = new Me();
        me.special = List.of();
        p.specials = List.of("농업인");
        p.support = "스마트팜 취업 및 창업을 원하는 청년을 선발하여 교육"; // 농업인이 아니어도 되는데 사업 분야가 칸에 들어감
        expect(NEEDS_CHECK, Reason.VALUE_CONFLICT, check(ConditionType.SPECIAL, p, me));
        p.support = "청년농업인의 기술 창업 지원";
        expect(NOT_MET, Reason.NOT_MATCHED, check(ConditionType.SPECIAL, p, me));

        p.specials = List.of("기초생활수급자");
        p.support = "기초생활수급자, 차상위계층, 학자금 지원구간 4구간 이하";
        expect(NEEDS_CHECK, Reason.VALUE_CONFLICT, check(ConditionType.SPECIAL, p, me));
        me.special = List.of("기초생활수급자");
        expect(MET, Reason.MATCHED, check(ConditionType.SPECIAL, p, me));
    }

    @Test
    void 누구_소득인지_모르면_혼자이고_상한_안일_때만_정한다() {
        Policy p = new Policy();
        p.incomeType = "연소득";
        p.incomeMax = 7000L;
        Me me = new Me();
        me.income = 60_000_000L;
        me.marital = "미혼";
        expect(MET, Reason.MATCHED, check(ConditionType.INCOME, p, me));
        me.marital = "기혼"; // 배우자 소득을 더하면 넘을 수도 있다
        expect(NEEDS_CHECK, Reason.DIFFERENT_BASIS, check(ConditionType.INCOME, p, me));
        me.marital = null;
        expect(NEEDS_CHECK, Reason.DIFFERENT_BASIS, check(ConditionType.INCOME, p, me));
        me.marital = "미혼";
        me.income = 80_000_000L; // 신혼 예정이면 상한이 더 높은 대출이 있다
        expect(NEEDS_CHECK, Reason.DIFFERENT_BASIS, check(ConditionType.INCOME, p, me));
    }

    @Test
    void 소득은_만원과_원을_맞춰_비교() {
        Policy p = new Policy();
        p.support = "연 3,500만원 이하(직전년도 신고소득 기준)";
        p.incomeType = "연소득";
        Me me = new Me();
        for (long max : new long[]{3500, 35_000_000}) { // 만원으로 적힌 값과 원으로 적힌 값
            p.incomeMax = max;
            me.income = 35_000_000L;
            expect(MET, Reason.MATCHED, check(ConditionType.INCOME, p, me));
            me.income = 35_010_000L;
            expect(NOT_MET, Reason.NOT_MATCHED, check(ConditionType.INCOME, p, me));
            me.income = null;
            expect(NEEDS_CHECK, Reason.PROFILE_EMPTY, check(ConditionType.INCOME, p, me));
        }
    }

    @Test
    void 소득_기준이_다르면_확인_필요() {
        Policy p = new Policy();
        p.incomeType = "연소득";
        Me me = new Me();
        me.income = 90_000_000L;
        p.incomeMax = 534L; // 월 소득이 연소득 칸에 들어간 정책
        expect(NEEDS_CHECK, Reason.DIFFERENT_BASIS, check(ConditionType.INCOME, p, me));
        p.incomeMax = 7500L;
        p.title = "신혼부부 전용 전세자금";
        expect(NEEDS_CHECK, Reason.DIFFERENT_BASIS, check(ConditionType.INCOME, p, me));

        p.incomeType = "기타";
        p.incomeText = "기준 중위소득 150% 이하";
        ConditionCheck c = check(ConditionType.INCOME, p, me);
        expect(NEEDS_CHECK, Reason.TEXT_ONLY, c);
        assertEquals("기준 중위소득 150% 이하", c.evidence());
        p.incomeText = null;
        expect(NEEDS_CHECK, Reason.VALUE_EMPTY, check(ConditionType.INCOME, p, me));
    }

    @Test
    void 글로만_적힌_조건은_원문을_붙여_확인_필요() {
        Policy p = new Policy();
        p.extra = "무주택 세대주";
        p.exclusion = "해당사항 없음";
        Eligibility e = EligibilityRules.judge(p.build(), new Me().build(), TODAY);
        assertEquals(NEEDS_CHECK, e.result());
        assertEquals("무주택 세대주", e.checks().getLast().evidence()); // '해당사항 없음'은 조건으로 치지 않음
    }

    @Test
    void 전체_결과는_미충족이_확인_필요보다_먼저() {
        Policy p = new Policy();
        assertEquals(MET, EligibilityRules.judge(p.build(), new Me().build(), TODAY).result());
        p.extra = "무주택 세대주";
        p.max = 23;
        assertEquals(NOT_MET, EligibilityRules.judge(p.build(), born("1998-05-14").build(), TODAY).result());
    }

    @ParameterizedTest
    @CsvSource(nullValues = "null", value = {
            "recruit, 간호사 면허증 소지자, NEEDS_CHECK, TEXT_ONLY", "training, null, NEEDS_CHECK, VALUE_EMPTY",
            "culture, 누구나, MET, NO_LIMIT", "culture, 서울도서관 회원, NEEDS_CHECK, TEXT_ONLY"})
    void 정책이_아닌_공고(String source, String text, ConditionResult result, Reason reason) {
        ItemConditions item = new ItemConditions(source + ":test", source, "시험", null, null, null, null, null, null, null, null,
                null, null, null, null, null, null, null, null, text);
        Eligibility e = EligibilityRules.judge(item, new Me().build(), TODAY);
        assertEquals(result, e.result());
        assertEquals(reason, e.checks().getFirst().reason());
    }
}
