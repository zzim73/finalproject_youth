package com.youth.backend.assistant;

import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Repository;

import java.time.LocalDate;
import java.util.List;

/** 신청한 사람이 돈을 받는 정책 중 아직 마감 전인 공고를 한 번에 꺼낸다 */
@Repository
class BenefitRepository {
    // 상태 규칙: 1. 끝남(신청 마감일, 없으면 사업 종료일이 지났거나 최근 7일 안에 찾은 공고에서 마감 확인)
    // 2. 시작 전(신청 시작일, 신청 날짜 둘 다 없으면 사업 시작일 > 오늘) → 1·2는 WHERE에서 제외
    // 3. 신청 가능(신청 마감일 있음 또는 구분 '상시', period_known=true) 4. 확인 필요(나머지, period_known=false)
    private static final String SQL = """
            select i.item_id, i.title, i.org, p.lclsf_nm[1] as lclsf, p.plcy_sprt_cn, i.summary, p.pay_to,
                   to_jsonb(p)->>'pay_amount' as amount, -- shortcut: 팀 DB에 칸을 만들기 전에도 돌게, 만든 뒤에는 p.pay_amount로
                   (i.apply_end is not null or p.aply_prd_se_cd_nm is not distinct from '상시') as period_known,
                   p.plcy_aply_mthd_cn as how, d.card->>'status' as doc_status,
                   -- 최근에 찾아 둔 서류 이름이 있으면 그것을, 없으면 정책에 적힌 제출 서류를 쓴다 (app/secretary.py의 doc_info와 같은 순서)
                   coalesce((select string_agg(x->>'name', ', ') from jsonb_array_elements(d.card->'docs') x),
                            p.sbmsn_dcmnt_cn) as docs
            from item i
            join policy p on p.item_id = i.item_id
            left join item_doc d on d.item_id = i.item_id and d.checked_at > now() - interval '7 days'
            where i.source = 'policy'
              and i.is_active
              and i.cash_type in ('현금', '현금성')
              and p.pay_to <> '안 받음' -- 아직 안 읽은 정책(빈칸)도 빠진다. analysis/pay_to.py가 채운다
              and (coalesce(i.apply_end, p.biz_prd_end_ymd) is null
                   or coalesce(i.apply_end, p.biz_prd_end_ymd) >= :today)
              and (d.card->'period'->>'kind' = '마감됨'
                   or (d.card->'period'->>'kind' = '기간'
                       and d.card->'period'->>'end' < cast(:today as text))) is not true
              and (i.apply_start is null or i.apply_start <= :today)
              and (i.apply_start is not null or i.apply_end is not null
                   or p.biz_prd_bgng_ymd is null or p.biz_prd_bgng_ymd <= :today)
            order by i.item_id desc""";

    private final JdbcClient db;

    BenefitRepository(JdbcClient db) {
        this.db = db;
    }

    List<Row> findOpenCashPolicies(LocalDate today) {
        return db.sql(SQL).param("today", today)
                .query((row, n) -> new Row(
                        row.getString("item_id"), row.getString("title"), row.getString("org"),
                        row.getString("lclsf"), row.getString("plcy_sprt_cn"), row.getString("summary"),
                        row.getString("pay_to"), row.getString("amount"), row.getBoolean("period_known"),
                        row.getString("how"), row.getString("doc_status"), row.getString("docs")))
                .list();
    }

    record Row(String itemId, String title, String org, String lclsf, String support, String summary,
               String payTo, String amount, boolean periodKnown, String how, String docStatus, String docs) {
    }
}
