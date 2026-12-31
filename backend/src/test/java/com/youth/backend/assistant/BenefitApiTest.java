package com.youth.backend.assistant;

import com.youth.backend.user.User;
import com.youth.backend.user.UserRepository;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.request.RequestPostProcessor;
import org.springframework.transaction.annotation.Transactional;
import tools.jackson.core.type.TypeReference;
import tools.jackson.databind.json.JsonMapper;

import java.nio.charset.StandardCharsets;
import java.time.LocalDate;
import java.time.ZoneId;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.authentication;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.csrf;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** 시험용 공고를 넣고 맞는 지원금 목록을 확인한 뒤 되돌린다(@Transactional) */
@SpringBootTest
@AutoConfigureMockMvc
@Transactional
class BenefitApiTest {
    private static final String PREFIX = "9999999900";
    private static final ZoneId KOREA = ZoneId.of("Asia/Seoul");

    @Autowired MockMvc mvc;
    @Autowired UserRepository users;
    @Autowired JdbcTemplate db;
    @Autowired JsonMapper json;
    RequestPostProcessor me;

    @BeforeEach
    void 회원() {
        Long id = users.saveAndFlush(new User("benefit-me@example.com", "시험회원", "hash")).getUserId();
        me = authentication(UsernamePasswordAuthenticationToken.authenticated(id, null, List.of()));
    }

    void saveProfile(String body) throws Exception {
        mvc.perform(put("/api/me/profile").with(me).with(csrf())
                .contentType(MediaType.APPLICATION_JSON).content(body))
                .andExpect(status().isOk());
    }

    void insertPolicy(String no, String title, String org, String summary, String cashType, boolean active,
                      int ageMin, int ageMax, LocalDate applyEnd, LocalDate bizEnd,
                      String lclsf, String support, String policyCashType, String earnType, String earnEtc, String extra) {
        String id = "policy:" + no;
        db.update("""
                insert into item (item_id, source, category, title, org, summary, age_min, age_max, apply_end, cash_type, is_active)
                values (?, 'policy', '정책', ?, ?, ?, ?, ?, ?, ?, ?)""",
                id, title, org, summary, ageMin, ageMax, applyEnd, cashType, active);
        db.update("""
                insert into policy (item_id, lclsf_nm, plcy_sprt_cn, cash_type, biz_prd_end_ymd,
                                    zip_cd_nm, job_cd_nm, school_cd_nm, plcy_major_cd_nm,
                                    sbiz_cd_nm, mrg_stts_cd_nm, earn_cnd_se_cd_nm, earn_etc_cn, add_aply_qlfc_cnd_cn, pay_to)
                values (?, cast(? as text[]), ?, ?, ?, '{서울 전체}', '{제한없음}', '{제한없음}', '{제한없음}', '{제한없음}', '제한없음', ?, ?, ?, '개인')""",
                id, lclsf, support, policyCashType, bizEnd, earnType, earnEtc, extra);
    }

    List<Map<String, Object>> myTestBenefits() throws Exception {
        String body = mvc.perform(get("/api/assistant/benefits").with(me))
                .andExpect(status().isOk())
                .andReturn().getResponse().getContentAsString(StandardCharsets.UTF_8);
        List<Map<String, Object>> all = json.readValue(body, new TypeReference<List<Map<String, Object>>>() {});
        return all.stream().filter(b -> String.valueOf(b.get("policyNo")).startsWith(PREFIX)).toList();
    }

    @Test
    @SuppressWarnings("unchecked")
    void 충족과_확인필요만_관심분야_순서로_돌려줌() throws Exception {
        LocalDate today = LocalDate.now(KOREA);
        saveProfile("{\"birthDate\":\"" + today.minusYears(27) + "\",\"regionSido\":\"서울\",\"regionGu\":\"마포구\",\"interests\":[\"문화\"]}");

        // 01: 충족 + 현금 + 오늘 마감 + 반각 점 대분류(관심 분야 '문화' 포함) + 300자 넘김
        insertPolicy(PREFIX + "01", "문화 지원금", "서울시", "요약", "현금", true,
                19, 39, today, null, "{복지\uFF65문화}", "지".repeat(350), "현금", "제한없음", null, null);
        // 02: 충족 + 현금성 + 마감 없음 + 지원 내용 공백(요약 대체) + 관심 밖 분야(번호는 더 큼)
        insertPolicy(PREFIX + "02", "일자리 지원금", "고용부", "요약 지원 내용", "현금성", true,
                19, 39, null, null, "{일자리}", "   ", "현금성", "제한없음", null, null);
        // 03: 확인 필요 + 사업 종료일 남음 + 결혼 미입력(원문 없음) + 소득 글 조건 + 200자 넘는 추가 자격
        insertPolicy(PREFIX + "03", "교육 지원금", "교육부", "요약", "현금", true,
                19, 39, null, today.plusDays(1), "{교육}", "교육비 지원", "현금", "기타", "중위소득 150% 이하", "가".repeat(198) + "😀".repeat(10));
        db.update("update policy set mrg_stts_cd_nm = '미혼' where item_id = ?", "policy:" + PREFIX + "03");

        // 제외 대상: 미충족 / item.cash_type 아님 / 신청 마감 / 사업 종료 / 꺼짐 / 정책 아님
        insertPolicy(PREFIX + "04", "나이 미충족", "기관", null, "현금", true,
                90, 95, null, null, "{일자리}", "지원", "현금", "제한없음", null, null);
        insertPolicy(PREFIX + "05", "현금 아님", "기관", null, "아님", true,
                19, 39, null, null, "{일자리}", "지원", "현금", "제한없음", null, null);
        insertPolicy(PREFIX + "06", "신청 마감", "기관", null, "현금", true,
                19, 39, today.minusDays(1), today.plusDays(10), "{일자리}", "지원", "현금", "제한없음", null, null);
        insertPolicy(PREFIX + "07", "사업 종료", "기관", null, "현금", true,
                19, 39, null, today.minusDays(1), "{일자리}", "지원", "현금", "제한없음", null, null);
        insertPolicy(PREFIX + "08", "꺼진 공고", "기관", null, "현금", false,
                19, 39, null, null, "{일자리}", "지원", "현금", "제한없음", null, null);
        db.update("""
                insert into item (item_id, source, category, title, cash_type, is_active)
                values (?, 'recruit', '일자리', '채용 공고', '현금', true)""", "recruit:" + PREFIX + "09");

        List<Map<String, Object>> got = myTestBenefits();
        assertThat(got).extracting(b -> b.get("policyNo"))
                .containsExactly(PREFIX + "01", PREFIX + "02", PREFIX + "03");

        Map<String, Object> first = got.get(0);
        assertThat(first.get("title")).isEqualTo("문화 지원금");
        assertThat(first.get("org")).isEqualTo("서울시");
        assertThat(first.get("group")).isEqualTo("금융·복지·문화");
        assertThat(first.get("support")).isEqualTo("지".repeat(299) + "…");
        assertThat(first.get("matched")).isEqualTo(true);
        assertThat((List<?>) first.get("checks")).isEmpty();

        Map<String, Object> second = got.get(1);
        assertThat(second.get("group")).isEqualTo("일자리");
        assertThat(second.get("support")).isEqualTo("요약 지원 내용");
        assertThat(second.get("matched")).isEqualTo(true);

        Map<String, Object> third = got.get(2);
        assertThat(third.get("group")).isEqualTo("교육·훈련");
        assertThat(third.get("matched")).isEqualTo(false);
        List<Map<String, Object>> checks = (List<Map<String, Object>>) third.get("checks");
        assertThat(checks).hasSize(3);
        assertThat(checks.get(0)).containsOnlyKeys("condition", "reason", "evidence");
        assertThat(checks.get(0).get("condition")).isEqualTo("결혼");
        assertThat(checks.get(0).get("reason")).isEqualTo("프로필에 아직 안 적은 내용이에요");
        assertThat(checks.get(0).get("evidence")).isNull();
        assertThat(checks.get(1).get("condition")).isEqualTo("소득");
        assertThat(checks.get(1).get("reason")).isEqualTo("조건이 글로만 적혀 있어요");
        assertThat(checks.get(1).get("evidence")).isEqualTo("중위소득 150% 이하");
        assertThat(checks.get(2).get("condition")).isEqualTo("추가 자격");
        assertThat(checks.get(2).get("evidence")).isEqualTo("가".repeat(198) + "😀…");
    }

    @Test
    void 관심_분야가_없어도_분야_분류와_최신순이_동작함() throws Exception {
        LocalDate today = LocalDate.now(KOREA);
        saveProfile("{\"birthDate\":\"" + today.minusYears(27) + "\",\"regionSido\":\"서울\"}");

        insertPolicy(PREFIX + "11", "주거 공고", "기관", null, "현금", true,
                19, 39, null, null, "{주거}", "지원", "현금", "제한없음", null, null);
        insertPolicy(PREFIX + "12", "참여 공고", "기관", null, "현금", true,
                19, 39, null, null, "{참여\uFF65권리}", "지원", "현금", "제한없음", null, null);
        insertPolicy(PREFIX + "13", "금융 공고", "기관", null, "현금", true,
                19, 39, null, null, "{금융}", "지원", "현금", "제한없음", null, null);
        insertPolicy(PREFIX + "14", "분류 없음", "기관", null, "현금", true,
                19, 39, null, null, null, "지원", "현금", "제한없음", null, null);

        List<Map<String, Object>> got = myTestBenefits();
        assertThat(got).extracting(b -> b.get("policyNo"))
                .containsExactly(PREFIX + "14", PREFIX + "13", PREFIX + "12", PREFIX + "11");
        assertThat(got).extracting(b -> b.get("group"))
                .containsExactly("기타", "금융·복지·문화", "참여·교류", "주거");
    }

    void insertPayTo(String no, String payTo) {
        insertPolicy(PREFIX + no, payTo + " 지원금", "기관", null, "현금", true,
                19, 39, null, null, "{일자리}", "지원", "현금", "제한없음", null, null);
        db.update("update policy set pay_to = ? where item_id = ?", payTo, "policy:" + PREFIX + no);
    }

    @Test
    void 돈을_받는_사람이_나와_다르면_빠지고_드문_상황은_따로_표시함() throws Exception {
        String birth = "{\"birthDate\":\"" + LocalDate.now(KOREA).minusYears(27) + "\",\"regionSido\":\"서울\"";
        insertPayTo("21", "개인");
        insertPayTo("22", "학생");
        insertPayTo("23", "사업자");
        insertPayTo("24", "특별");
        insertPayTo("25", "안 받음");
        insertPayTo("26", null); // 새로 들어와서 아직 안 읽은 정책
        insertPayTo("27", "특별");
        db.update("update policy set sbiz_cd_nm = '{한부모가정}' where item_id = ?", "policy:" + PREFIX + "27");

        saveProfile(birth + ",\"schoolStatus\":\"대학 졸업\",\"jobStatus\":\"미취업자\",\"specialConditions\":[\"한부모가정\"]}");
        List<Map<String, Object>> graduate = myTestBenefits();
        assertThat(graduate).extracting(b -> b.get("policyNo")).containsExactly(PREFIX + "27", PREFIX + "24", PREFIX + "21");
        // 특별 조건에 고른 한부모가정은 보통 지원금처럼 보여 준다
        assertThat(graduate).extracting(b -> b.get("special")).containsExactly(false, true, false);

        saveProfile(birth + ",\"schoolStatus\":\"대학 재학\",\"jobStatus\":\"(예비)창업자\"}");
        assertThat(myTestBenefits()).extracting(b -> b.get("policyNo")).contains(PREFIX + "22", PREFIX + "23");

        saveProfile(birth + "}"); // 학력과 취업 상태를 안 적었으면 모르니까 남긴다
        assertThat(myTestBenefits()).extracting(b -> b.get("policyNo")).contains(PREFIX + "22", PREFIX + "23");
    }

    @Test
    void 시작_전_정책은_빠지고_오늘_시작하는_정책은_남음() throws Exception {
        LocalDate today = LocalDate.now(KOREA);
        saveProfile("{\"birthDate\":\"" + today.minusYears(27) + "\",\"regionSido\":\"서울\"}");

        // 31: 신청 시작일 오늘 → 남음
        insertPolicy(PREFIX + "31", "오늘 신청 시작", "기관", null, "현금", true,
                19, 39, today.plusDays(10), null, "{일자리}", "지원", "현금", "제한없음", null, null);
        db.update("update item set apply_start = ? where item_id = ?", today, "policy:" + PREFIX + "31");

        // 32: 신청 시작일 내일 → 빠짐
        insertPolicy(PREFIX + "32", "내일 신청 시작", "기관", null, "현금", true,
                19, 39, today.plusDays(10), null, "{일자리}", "지원", "현금", "제한없음", null, null);
        db.update("update item set apply_start = ? where item_id = ?", today.plusDays(1), "policy:" + PREFIX + "32");

        // 33: 신청 날짜 둘 다 없고 사업 시작일 오늘 → 남음
        insertPolicy(PREFIX + "33", "오늘 사업 시작", "기관", null, "현금", true,
                19, 39, null, today.plusDays(10), "{일자리}", "지원", "현금", "제한없음", null, null);
        db.update("update policy set biz_prd_bgng_ymd = ? where item_id = ?", today, "policy:" + PREFIX + "33");

        // 34: 신청 날짜 둘 다 없고 사업 시작일 내일 → 빠짐
        insertPolicy(PREFIX + "34", "내일 사업 시작", "기관", null, "현금", true,
                19, 39, null, today.plusDays(10), "{일자리}", "지원", "현금", "제한없음", null, null);
        db.update("update policy set biz_prd_bgng_ymd = ? where item_id = ?", today.plusDays(1), "policy:" + PREFIX + "34");

        // 35: 신청 마감일만 있고 사업 시작일 내일 → 시작 전으로 보지 않아 남음
        insertPolicy(PREFIX + "35", "마감일만 있음", "기관", null, "현금", true,
                19, 39, today.plusDays(10), null, "{일자리}", "지원", "현금", "제한없음", null, null);
        db.update("update policy set biz_prd_bgng_ymd = ? where item_id = ?", today.plusDays(1), "policy:" + PREFIX + "35");

        List<Map<String, Object>> got = myTestBenefits();
        assertThat(got).extracting(b -> b.get("policyNo"))
                .containsExactly(PREFIX + "35", PREFIX + "33", PREFIX + "31");
    }

    @Test
    void 신청_기간_확인_여부를_표시하고_모르는_정책도_목록에_남김() throws Exception {
        LocalDate today = LocalDate.now(KOREA);
        saveProfile("{\"birthDate\":\"" + today.minusYears(27) + "\",\"regionSido\":\"서울\"}");

        // 41: 신청 마감일 있음 (구분이 '마감'이라도 마감일이 남았으면 true)
        insertPolicy(PREFIX + "41", "마감일 있음", "기관", null, "현금", true,
                19, 39, today.plusDays(10), null, "{일자리}", "지원", "현금", "제한없음", null, null);
        db.update("update policy set aply_prd_se_cd_nm = '마감' where item_id = ?", "policy:" + PREFIX + "41");

        // 42: '상시'이고 날짜 없음 → true
        insertPolicy(PREFIX + "42", "상시 지원", "기관", null, "현금", true,
                19, 39, null, null, "{일자리}", "지원", "현금", "제한없음", null, null);
        db.update("update policy set aply_prd_se_cd_nm = '상시' where item_id = ?", "policy:" + PREFIX + "42");

        // 43: '마감'이고 날짜 없음 → false이지만 목록에는 남음
        insertPolicy(PREFIX + "43", "마감 글자만", "기관", null, "현금", true,
                19, 39, null, null, "{일자리}", "지원", "현금", "제한없음", null, null);
        db.update("update policy set aply_prd_se_cd_nm = '마감' where item_id = ?", "policy:" + PREFIX + "43");

        // 44: 구분 null이고 사업 종료일만 남음 → false
        insertPolicy(PREFIX + "44", "사업 종료일만", "기관", null, "현금", true,
                19, 39, null, today.plusDays(10), "{일자리}", "지원", "현금", "제한없음", null, null);

        List<Map<String, Object>> got = myTestBenefits();
        assertThat(got).extracting(b -> b.get("policyNo"))
                .containsExactly(PREFIX + "44", PREFIX + "43", PREFIX + "42", PREFIX + "41");
        assertThat(got).extracting(b -> b.get("periodKnown"))
                .containsExactly(false, false, true, true);
    }

    void insertFound(String no, String card, int daysAgo) {
        db.update("insert into item_doc (item_id, card, checked_at) values (?, cast(? as jsonb), now() - ? * interval '1 day')",
                "policy:" + PREFIX + no, card, daysAgo);
    }

    @Test
    void 서류는_찾아_둔_결과_정책에_적힌_글_모름_순서로_알려_줌() throws Exception {
        saveProfile("{\"birthDate\":\"" + LocalDate.now(KOREA).minusYears(27) + "\",\"regionSido\":\"서울\"}");
        for (int i = 51; i <= 55; i++) insertPayTo(String.valueOf(i), "개인");
        db.update("update policy set sbmsn_dcmnt_cn = '신청서 &middot; 동의서' where item_id in (?, ?, ?)",
                "policy:" + PREFIX + "51", "policy:" + PREFIX + "53", "policy:" + PREFIX + "55");
        db.update("update policy set sbmsn_dcmnt_cn = ' ', plcy_aply_mthd_cn = '방문 신청' where item_id = ?", "policy:" + PREFIX + "52");
        insertFound("53", "{\"status\":\"찾음\",\"docs\":[{\"name\":\"지원서\"},{\"name\":\"등본\"}]}", 1);
        insertFound("54", "{\"status\":\"서류필요없음\",\"docs\":[]}", 1);
        insertFound("55", "{\"status\":\"서류필요없음\",\"docs\":[]}", 8); // 오래된 결과는 안 믿는다

        List<Map<String, Object>> got = myTestBenefits();
        assertThat(got).extracting(b -> b.get("policyNo")).containsExactly(
                PREFIX + "55", PREFIX + "54", PREFIX + "53", PREFIX + "52", PREFIX + "51");
        assertThat(got).extracting(b -> b.get("docs"))
                .containsExactly("신청서 · 동의서", null, "지원서, 등본", null, "신청서 · 동의서");
        assertThat(got).extracting(b -> b.get("docStatus")).containsExactly(null, "서류필요없음", "찾음", null, null);
        assertThat(got.get(3).get("how")).isEqualTo("방문 신청");
    }

    @Test
    void 최근_공고에서_마감이_확인된_정책은_빠지고_나머지는_남음() throws Exception {
        LocalDate today = LocalDate.now(KOREA);
        saveProfile("{\"birthDate\":\"" + today.minusYears(27) + "\",\"regionSido\":\"서울\"}");
        for (int i = 61; i <= 66; i++) insertPayTo(String.valueOf(i), "개인");

        insertFound("61", "{\"period\":{\"kind\":\"마감됨\",\"end\":null}}", 1);
        insertFound("62", "{\"period\":{\"kind\":\"기간\",\"end\":\"" + today.minusDays(1) + "\"}}", 1);
        insertFound("63", "{\"period\":{\"kind\":\"기간\",\"end\":\"" + today + "\"}}", 1);
        insertFound("64", "{\"period\":{\"kind\":\"상시\",\"end\":null}}", 1);
        insertFound("65", "{\"period\":null}", 1);
        insertFound("66", "{\"period\":{\"kind\":\"기간\",\"end\":\"" + today.minusDays(1) + "\"}}", 8); // 7일 지난 기록은 무시

        assertThat(myTestBenefits()).extracting(b -> b.get("policyNo"))
                .containsExactlyInAnyOrder(PREFIX + "63", PREFIX + "64", PREFIX + "65", PREFIX + "66");
    }

    @Test
    void 로그인_안_하면_401() throws Exception {
        mvc.perform(get("/api/assistant/benefits"))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.code").value("LOGIN_REQUIRED"));
    }
}
