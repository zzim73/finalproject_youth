package com.youth.backend.item;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.transaction.annotation.Transactional;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** 시험용 공고를 하나 넣고 주소로 열어 본 뒤 되돌린다(@Transactional). 로그인은 하지 않는다 */
@SpringBootTest
@AutoConfigureMockMvc
@Transactional
class ItemApiTest {
    @Autowired MockMvc mvc;
    @Autowired JdbcTemplate db;

    @Test
    void 공고_번호로_보기() throws Exception {
        db.update("""
                insert into item (item_id, source, category, title, region_sido, age_min, apply_end, cash_type, tags, is_active)
                values ('policy:api-test', 'policy', '정책', '시험 공고', '{서울}', 19, '2026-12-31', '현금', '{청년,월세}', false)""");
        db.update("""
                insert into policy (item_id, plcy_nm, sbmsn_dcmnt_cn, aply_ymd_end, job_cd_nm, ref_url_addr1)
                values ('policy:api-test', '시험 정책', '신분증', '2026-12-31', '{재직자,구직자}', 'https://example.com')""");

        mvc.perform(get("/api/items/policy:api-test")).andExpect(status().isOk())
                .andExpect(jsonPath("$.itemId").value("policy:api-test"))
                .andExpect(jsonPath("$.title").value("시험 공고"))
                .andExpect(jsonPath("$.regionSido[0]").value("서울"))
                .andExpect(jsonPath("$.ageMin").value(19))
                .andExpect(jsonPath("$.applyEnd").value("2026-12-31"))
                .andExpect(jsonPath("$.alwaysOpen").value(false))
                .andExpect(jsonPath("$.cashType").value("현금"))
                .andExpect(jsonPath("$.tags[1]").value("월세"))
                .andExpect(jsonPath("$.isActive").value(false))
                .andExpect(jsonPath("$.detail.sbmsnDcmntCn").value("신분증"))
                .andExpect(jsonPath("$.detail.aplyYmdEnd").value("2026-12-31"))
                .andExpect(jsonPath("$.detail.jobCdNm[1]").value("구직자"))
                .andExpect(jsonPath("$.detail.refUrlAddr1").value("https://example.com"))
                .andExpect(jsonPath("$.detail.itemId").doesNotExist());
    }

    @Test
    void 여섯_종류_모두_자기_상세_표에서() throws Exception {
        for (String[] s : new String[][]{{"policy", "policy", "plcyNm"}, {"recruit", "recruit", "recrutPbancTtl"},
                {"training", "training", "title"}, {"culture", "culture_event", "title"},
                {"housing_rent", "housing_rent", "pblancNm"}, {"housing_sale", "housing_sale", "pblancNm"}}) {
            String id = s[0] + ":api-test", column = s[2].replaceAll("([A-Z])", "_$1").toLowerCase();
            db.update("insert into item (item_id, source, category, title) values (?, ?, '시험', '시험')", id, s[0]);
            db.update("insert into " + s[1] + " (item_id, " + column + ") values (?, ?)", id, s[1] + " 상세");
            mvc.perform(get("/api/items/" + id)).andExpect(status().isOk())
                    .andExpect(jsonPath("$.detail." + s[2]).value(s[1] + " 상세"));
        }
    }

    @Test
    void 없는_공고는_404() throws Exception {
        mvc.perform(get("/api/items/policy:no-such-item")).andExpect(status().isNotFound())
                .andExpect(jsonPath("$.code").value("NOT_FOUND"));
    }
}
