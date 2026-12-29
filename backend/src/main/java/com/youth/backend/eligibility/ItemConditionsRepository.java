package com.youth.backend.eligibility;

import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Repository;

import java.sql.Array;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.List;

/** 판정에 쓸 칸만 꺼낸다. 검색 결과 여러 건을 한 번에 보므로 공고마다 따로 묻지 않는다 */
@Repository
class ItemConditionsRepository {
    private static final String SQL = """
            select i.item_id, i.source, i.title, i.org, i.age_min, i.age_max,
                   p.zip_cd_nm,
                   p.job_cd_nm, p.school_cd_nm, p.plcy_major_cd_nm, p.sbiz_cd_nm, p.mrg_stts_cd_nm,
                   p.earn_cnd_se_cd_nm, p.earn_max_amt, p.earn_etc_cn,
                   p.plcy_expln_cn, p.plcy_sprt_cn, p.add_aply_qlfc_cnd_cn, p.ptcp_prp_trgt_cn,
                   coalesce(r.aply_qlfc_cn, c.use_trgt) as source_text
            from item i
            left join policy p on p.item_id = i.item_id
            left join recruit r on r.item_id = i.item_id
            left join culture_event c on c.item_id = i.item_id
            where i.item_id in (:ids)""";

    private final JdbcClient db;

    ItemConditionsRepository(JdbcClient db) {
        this.db = db;
    }

    List<ItemConditions> findAll(List<String> itemIds) {
        if (itemIds.isEmpty()) return List.of(); // 빈 목록을 넣은 in ()은 SQL 오류
        return db.sql(SQL).param("ids", itemIds).query((row, n) -> read(row)).list();
    }

    private static ItemConditions read(ResultSet row) throws SQLException {
        return new ItemConditions(
                row.getString("item_id"), row.getString("source"), row.getString("title"), row.getString("org"),
                row.getObject("age_min", Integer.class), row.getObject("age_max", Integer.class),
                list(row, "zip_cd_nm"), list(row, "job_cd_nm"), list(row, "school_cd_nm"), list(row, "plcy_major_cd_nm"),
                list(row, "sbiz_cd_nm"), row.getString("mrg_stts_cd_nm"),
                row.getString("earn_cnd_se_cd_nm"), row.getObject("earn_max_amt", Long.class), row.getString("earn_etc_cn"),
                row.getString("plcy_expln_cn"), row.getString("plcy_sprt_cn"),
                row.getString("add_aply_qlfc_cnd_cn"), row.getString("ptcp_prp_trgt_cn"), row.getString("source_text"));
    }

    private static List<String> list(ResultSet row, String column) throws SQLException {
        Array array = row.getArray(column);
        return array == null ? null : List.of((String[]) array.getArray());
    }
}
