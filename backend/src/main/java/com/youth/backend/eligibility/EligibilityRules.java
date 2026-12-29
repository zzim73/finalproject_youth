package com.youth.backend.eligibility;

import com.youth.backend.profile.ProfileDto;

import java.time.LocalDate;
import java.time.Period;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;

/**
 * 자격 판정 규칙. DB도 AI도 쓰지 않아서 같은 값을 넣으면 늘 같은 결과가 나온다.
 * 확실히 안 되는 것만 미충족으로 하고, 조금이라도 애매하면 확인 필요로 둔다 (받을 수 있는 혜택을 놓치지 않게)
 */
final class EligibilityRules {
    private static final String POLICY = "policy";
    private static final String CULTURE = "culture";
    private static final String ANYONE = "누구나";

    // 공고와 프로필에 똑같이 쓰이는 말
    private static final String UNLIMITED = "제한없음";
    private static final String OTHER = "기타";
    private static final String UNEMPLOYED = "미취업자";
    private static final String FOUNDER = "(예비)창업자";
    private static final Set<String> MAYBE_UNEMPLOYED = Set.of("단기근로자", "일용근로자", FOUNDER);
    private static final String FEMALE = "여성";
    private static final String SOLDIER = "군인";
    private static final String SMALL_BUSINESS = "중소기업";
    private static final String IN_SERVICE = "복무 중";
    private static final String SINGLE = "미혼";
    /** 특화 분야 칸의 값이 본문에도 조건으로 적혀 있는지 찾을 말. 칸에는 우대 대상이나 사업 분야가 들어가 있기도 하다 */
    private static final Map<String, Pattern> SPECIAL_IN_TEXT = Map.of(
            FEMALE, Pattern.compile("여성"), SOLDIER, Pattern.compile("군인|장병|병사|간부|복무"),
            "장애인", Pattern.compile("장애"), "한부모가정", Pattern.compile("한부모"), "지역인재", Pattern.compile("지역인재"),
            "농업인", Pattern.compile("농업인|청년농"), "기초생활수급자", Pattern.compile("수급자"));
    /** 기초생활수급자만 칸에 있어도 본문에서는 더 넓은 소득 계층을 받아 주는 장학금이 많다 */
    private static final Pattern WIDER_THAN_SPECIAL = Pattern.compile("차상위|지원\\s*구간");
    private static final String INCOME_YEARLY = "연소득";
    private static final Set<String> EMPTY_TEXTS = Set.of("", "-", "없음", "해당없음", "해당 없음", "해당사항 없음", "제한없음", "제한 없음");

    private static final int NO_UPPER_AGE = 99; // 공고는 '상한 없음'을 99·100·120·999로 적는다
    private static final int CHILD_AGE = 12; // 최대 나이가 이 이하면 신청자가 아니라 자녀 나이다 (부모급여 등)

    private static final long WON_PER_MANWON = 10_000;
    private static final long LOOKS_LIKE_WON = 1_000_000; // 소득은 만원 단위인데 원으로 적힌 값이 섞여 들어와도 맞게
    private static final long LOWEST_YEARLY_MANWON = 1_000; // 이보다 적으면 연소득이 아니라 월 소득을 옮긴 값이다 (예: 534만원)
    private static final Pattern COUPLE_TITLE = Pattern.compile("신혼|신생아");
    private static final Pattern COUPLE_INCOME = Pattern.compile("부부\\s*합산|배우자의 합산|신혼가구");
    private static final Pattern OWN_INCOME = Pattern.compile("신고\\s*소득|본인\\s*(?:의\\s*)?(?:연\\s*)?소득|개인\\s*소득");

    private static final String NATIONWIDE = "전국";
    private static final String WHOLE = " 전체";
    private static final String PARTLY = " 일부";
    private static final String SEOUL = "서울";
    private static final Pattern LOCAL_GOVERNMENT = Pattern.compile("^\\S+(?:도|시|군|구)(?:\\s|$)|광역시|특별자치시|특별자치도|통합특별시");
    private static final Pattern SEOUL_OFFICE = Pattern.compile(
            "^(?:서울|(?:강남|강동|강북|강서|관악|광진|구로|금천|노원|도봉|동대문|동작|마포|서대문|서초|성동|성북|송파|양천|영등포|용산|은평|종로|중|중랑)구(?:\\s|$))");

    private EligibilityRules() {
    }

    static Eligibility judge(ItemConditions item, ProfileDto me, LocalDate today) {
        if (!POLICY.equals(item.source())) return Eligibility.of(item.itemId(), List.of(otherSource(item)));

        List<ConditionCheck> checks = new ArrayList<>(List.of(
                age(item, me, today),
                region(item, me),
                listed(ConditionType.JOB, item.jobs(), me.jobStatus(), maybeJob(item.jobs(), me.jobStatus())),
                // 고졸 대상에 대졸이 지원해도 되는지는 공고마다 달라서 미충족으로 단정하지 않는다
                listed(ConditionType.SCHOOL, item.schools(), me.schoolStatus(), SchoolLevel.isAboveAll(me.schoolStatus(), orEmpty(item.schools()))),
                listed(ConditionType.MAJOR, item.majors(), me.major(), false),
                special(item, me),
                listed(ConditionType.MARITAL, item.marital() == null ? null : List.of(item.marital()), me.maritalStatus(), false),
                income(item, me)));
        addText(checks, ConditionType.EXTRA, item.extraText());
        addText(checks, ConditionType.EXCLUSION, item.exclusionText());
        return Eligibility.of(item.itemId(), checks);
    }

    /** 채용·훈련·주거·문화는 조건이 칸으로 정리돼 있지 않다. 지역 칸도 사는 곳 조건이 아니라 장소라서 보지 않는다 */
    private static ConditionCheck otherSource(ItemConditions item) {
        String text = item.sourceText();
        if (CULTURE.equals(item.source()) && text != null && text.strip().equals(ANYONE)) return ConditionCheck.noLimit(ConditionType.EXTRA);
        return isEmpty(text)
                ? ConditionCheck.needsCheck(ConditionType.EXTRA, Reason.VALUE_EMPTY, null, null, null)
                : ConditionCheck.needsCheck(ConditionType.EXTRA, Reason.TEXT_ONLY, null, null, text);
    }

    /**
     * 나이와 지역은 칸의 값만 비교한다. 본문의 예외(군 복무 연장, 그 지역에서 일하는 사람 등)는 공고마다 표현이 달라서
     * 단어로 찾으면 처음 보는 공고에서 놓친다. 예외는 답변할 때 LLM이 본문에서 확인한다
     */
    private static ConditionCheck age(ItemConditions item, ProfileDto me, LocalDate today) {
        Integer min = item.ageMin();
        Integer max = item.ageMax() == null || item.ageMax() >= NO_UPPER_AGE ? null : item.ageMax();
        boolean limited = min != null || max != null;
        String required = !limited ? null : (min == null ? "" : "만 " + min + "세") + "~" + (max == null ? "" : "만 " + max + "세");

        if (me.birthDate() == null)
            return !limited ? ConditionCheck.noLimit(ConditionType.AGE)
                    : ConditionCheck.needsCheck(ConditionType.AGE, Reason.PROFILE_EMPTY, required, null, null);

        int age = Period.between(me.birthDate(), today).getYears();
        String mine = "만 " + age + "세";
        if (max != null && max <= CHILD_AGE)
            return ConditionCheck.needsCheck(ConditionType.AGE, Reason.DIFFERENT_BASIS, required, mine, null);

        boolean met = (min == null || min <= age) && (max == null || age <= max);
        return limited ? ConditionCheck.compared(ConditionType.AGE, met, required, mine) : ConditionCheck.noLimit(ConditionType.AGE);
    }

    private static ConditionCheck region(ItemConditions item, ProfileDto me) {
        List<String> regions = orEmpty(item.regions());
        String mine = me.regionSido() == null ? null : me.regionGu() == null ? me.regionSido() : me.regionSido() + " " + me.regionGu();
        if (regions.isEmpty()) return ConditionCheck.needsCheck(ConditionType.REGION, Reason.VALUE_EMPTY, null, mine, null);

        String required = String.join(", ", regions);
        if (regions.contains(NATIONWIDE)) {
            String org = item.org() == null ? "" : item.org();
            // 지방 시·군이 자기 지역 사업을 '전국'으로 올린 것이 많다 (세종·의성 등)
            return LOCAL_GOVERNMENT.matcher(org).find() && !SEOUL_OFFICE.matcher(org).find()
                    ? ConditionCheck.needsCheck(ConditionType.REGION, Reason.VALUE_CONFLICT, required, mine, "주관 기관: " + org)
                    : ConditionCheck.noLimit(ConditionType.REGION);
        }
        if (me.regionSido() == null) return ConditionCheck.needsCheck(ConditionType.REGION, Reason.PROFILE_EMPTY, required, null, null);

        boolean guUnknown = false, partly = false;
        for (String region : regions) {
            if (region.endsWith(WHOLE) && covers(region, WHOLE, me.regionSido())
                    || region.equals(mine)) return ConditionCheck.compared(ConditionType.REGION, true, required, mine);
            guUnknown |= me.regionGu() == null && region.startsWith(me.regionSido() + " ");
            partly |= region.endsWith(PARTLY) && covers(region, PARTLY, me.regionSido());
        }
        if (partly) return ConditionCheck.needsCheck(ConditionType.REGION, Reason.PROFILE_UNCLEAR, required, mine, null);
        if (guUnknown) return ConditionCheck.needsCheck(ConditionType.REGION, Reason.PROFILE_EMPTY, required, mine, null);
        return ConditionCheck.compared(ConditionType.REGION, false, required, mine);
    }

    /** '광주·전남 전체'처럼 시도 두 개가 한 칸에 묶여 있기도 하다 */
    private static boolean covers(String region, String suffix, String sido) {
        return List.of(region.substring(0, region.length() - suffix.length()).split("·")).contains(sido);
    }

    /**
     * 목록 안에 내 값이 있으면 충족.
     * unclear는 목록에 없지만 해당할 수도 있는 경우다
     */
    private static ConditionCheck listed(ConditionType type, List<String> allowed, String mine, boolean unclear) {
        if (allowed == null || allowed.isEmpty()) return ConditionCheck.needsCheck(type, Reason.VALUE_EMPTY, null, mine, null);
        if (allowed.contains(UNLIMITED)) return ConditionCheck.noLimit(type);

        String required = String.join(", ", allowed);
        if (mine == null) return ConditionCheck.needsCheck(type, Reason.PROFILE_EMPTY, required, null, null);
        // 내 '기타'와 공고의 '기타'가 같은 것이라는 보장이 없다
        if (mine.equals(OTHER)) return ConditionCheck.needsCheck(type, Reason.PROFILE_UNCLEAR, required, mine, null);
        if (allowed.contains(mine)) return ConditionCheck.compared(type, true, required, mine);
        if (allowed.contains(OTHER)) return ConditionCheck.needsCheck(type, Reason.OTHER_LISTED, required, mine, null);
        if (unclear) return ConditionCheck.needsCheck(type, Reason.PROFILE_UNCLEAR, required, mine, null);
        return ConditionCheck.compared(type, false, required, mine);
    }

    /**
     * 프로필은 취업 상태를 하나만 고른다. 창업을 준비하는 미취업자·재직자가 창업 정책을 놓치지 않게,
     * 짧게 일하는 사람과 창업 준비자도 미취업자로 봐 주는 정책을 놓치지 않게 확인 필요로 둔다
     */
    private static boolean maybeJob(List<String> allowed, String mine) {
        return orEmpty(allowed).contains(FOUNDER)
                || mine != null && MAYBE_UNEMPLOYED.contains(mine) && orEmpty(allowed).contains(UNEMPLOYED);
    }

    private static ConditionCheck special(ItemConditions item, ProfileDto me) {
        List<String> allowed = orEmpty(item.specials());
        if (allowed.isEmpty()) return ConditionCheck.needsCheck(ConditionType.SPECIAL, Reason.VALUE_EMPTY, null, null, null);
        if (allowed.contains(UNLIMITED)) return ConditionCheck.noLimit(ConditionType.SPECIAL);

        // 공고의 '여성'과 '군인'은 프로필의 특별 조건이 아니라 성별·병역 칸에 있다
        Set<String> mine = new HashSet<>(orEmpty(me.specialConditions()));
        if (FEMALE.equals(me.gender())) mine.add(FEMALE);
        if (IN_SERVICE.equals(me.militaryStatus())) mine.add(SOLDIER);

        String required = String.join(", ", allowed);
        String shown = mine.isEmpty() ? null : String.join(", ", mine.stream().sorted().toList());
        if (allowed.stream().anyMatch(mine::contains)) return ConditionCheck.compared(ConditionType.SPECIAL, true, required, shown);
        if (allowed.contains(OTHER)) return ConditionCheck.needsCheck(ConditionType.SPECIAL, Reason.OTHER_LISTED, required, shown, null);
        if (allowed.stream().anyMatch(a -> unanswered(a, me)))
            return ConditionCheck.needsCheck(ConditionType.SPECIAL, Reason.PROFILE_EMPTY, required, shown, null);
        // 회사가 받는 지원인지 다니는 사람이 받는 지원인지 칸만으로는 모른다
        if (allowed.contains(SMALL_BUSINESS)) return ConditionCheck.needsCheck(ConditionType.SPECIAL, Reason.PROFILE_UNCLEAR, required, shown, null);
        String text = item.title() + "\n" + item.body();
        if (WIDER_THAN_SPECIAL.matcher(text).find() || allowed.stream().noneMatch(a -> SPECIAL_IN_TEXT.containsKey(a) && SPECIAL_IN_TEXT.get(a).matcher(text).find()))
            return ConditionCheck.needsCheck(ConditionType.SPECIAL, Reason.VALUE_CONFLICT, required, shown, item.body().strip());
        return ConditionCheck.compared(ConditionType.SPECIAL, false, required, shown);
    }

    private static boolean unanswered(String special, ProfileDto me) {
        return switch (special) {
            case FEMALE -> me.gender() == null;
            case SOLDIER -> me.militaryStatus() == null;
            default -> me.specialConditions() == null;
        };
    }

    private static ConditionCheck income(ItemConditions item, ProfileDto me) {
        String mine = me.annualIncome() == null ? null : "연소득 " + manwon(me.annualIncome());
        if (UNLIMITED.equals(item.incomeType())) return ConditionCheck.noLimit(ConditionType.INCOME);
        if (!INCOME_YEARLY.equals(item.incomeType()) || item.incomeMax() == null)
            return isEmpty(item.incomeText())
                    ? ConditionCheck.needsCheck(ConditionType.INCOME, Reason.VALUE_EMPTY, null, mine, null)
                    : ConditionCheck.needsCheck(ConditionType.INCOME, Reason.TEXT_ONLY, null, mine, item.incomeText());

        long limit = item.incomeMax() >= LOOKS_LIKE_WON ? item.incomeMax() : item.incomeMax() * WON_PER_MANWON;
        String required = "연소득 " + manwon(limit) + " 이하";
        if (limit < LOWEST_YEARLY_MANWON * WON_PER_MANWON
                || item.title() != null && COUPLE_TITLE.matcher(item.title()).find() || COUPLE_INCOME.matcher(item.body()).find())
            return ConditionCheck.needsCheck(ConditionType.INCOME, Reason.DIFFERENT_BASIS, required, mine, null);
        if (me.annualIncome() == null) return ConditionCheck.needsCheck(ConditionType.INCOME, Reason.PROFILE_EMPTY, required, null, null);
        boolean met = me.annualIncome() <= limit;
        // 누구 소득인지 안 적힌 정책은 부부 합산이거나 신혼·농업 소득을 따로 봐 주기도 한다. 그래서 혼자이고 상한 안에 들 때만 정한다
        if (!OWN_INCOME.matcher(item.body()).find() && !(met && SINGLE.equals(me.maritalStatus())))
            return ConditionCheck.needsCheck(ConditionType.INCOME, Reason.DIFFERENT_BASIS, required, mine, null);
        return ConditionCheck.compared(ConditionType.INCOME, met, required, mine);
    }

    private static String manwon(long won) {
        return won % WON_PER_MANWON == 0 ? String.format("%,d만원", won / WON_PER_MANWON) : String.format("%,d원", won);
    }

    /** 글의 뜻은 코드가 풀지 않고 원문을 그대로 붙인다. '공고문 참조'도 다른 곳에 조건이 있다는 뜻이라 남긴다 */
    private static void addText(List<ConditionCheck> checks, ConditionType type, String text) {
        if (!isEmpty(text)) checks.add(ConditionCheck.needsCheck(type, Reason.TEXT_ONLY, null, null, text.strip()));
    }

    private static boolean isEmpty(String text) {
        return text == null || EMPTY_TEXTS.contains(text.strip().replaceAll("\\.$", ""));
    }

    private static List<String> orEmpty(List<String> values) {
        return values == null ? List.of() : values;
    }
}
