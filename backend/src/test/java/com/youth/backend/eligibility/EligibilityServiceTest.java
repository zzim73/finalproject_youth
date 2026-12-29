package com.youth.backend.eligibility;

import com.youth.backend.profile.ProfileDto;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDate;
import java.util.List;

import static org.junit.jupiter.api.Assertions.assertEquals;

/** 시험용 공고를 넣고 진짜 DB에서 꺼내 판정한 뒤 되돌린다(@Transactional) */
@SpringBootTest
@Transactional
class EligibilityServiceTest {
    static final String CONDITIONS = """
            insert into policy (item_id, zip_cd_nm, job_cd_nm, school_cd_nm, plcy_major_cd_nm,
                                sbiz_cd_nm, mrg_stts_cd_nm, earn_cnd_se_cd_nm, add_aply_qlfc_cnd_cn)
            values (?, '{서울 전체}', '{제한없음}', '{제한없음}', '{제한없음}', '{제한없음}', '제한없음', '제한없음', ?)""";

    @Autowired EligibilityService eligibility;
    @Autowired JdbcTemplate db;

    void policy(String id, int min, int max, String extra) {
        db.update("insert into item (item_id, source, category, title, age_min, age_max) values (?, 'policy', '정책', '시험', ?, ?)", id, min, max);
        db.update(CONDITIONS, id, extra);
    }

    @Test
    void 충족_확인_필요_미충족_순서로_받은_순서를_지켜서() {
        policy("policy:elig-no", 90, 95, null);
        policy("policy:elig-check", 19, 39, "무주택 세대주");
        policy("policy:elig-ok2", 19, 39, null);
        policy("policy:elig-ok1", 19, 39, null);
        db.update("insert into item (item_id, source, category, title) values ('recruit:elig', 'recruit', '일자리', '시험')");
        db.update("insert into recruit (item_id, aply_qlfc_cn) values ('recruit:elig', '간호사 면허증 소지자')");
        ProfileDto me = new ProfileDto(LocalDate.now().minusYears(27), null, "서울", "마포구", null, null, null, null, null, null,
                null, null, null, null, null, null);

        List<Eligibility> found = eligibility.judge(List.of("policy:elig-no", "recruit:elig", "policy:elig-check", "policy:elig-ok2",
                "policy:no-such-item", "policy:elig-ok1", "policy:elig-ok1"), me);

        assertEquals(List.of("policy:elig-ok2", "policy:elig-ok1", "recruit:elig", "policy:elig-check", "policy:elig-no"),
                found.stream().map(Eligibility::itemId).toList());
        assertEquals("간호사 면허증 소지자", found.get(2).checks().getFirst().evidence());
        assertEquals(List.of(), eligibility.judge(List.of(), me));
    }
}
