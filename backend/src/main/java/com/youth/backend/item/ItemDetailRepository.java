package com.youth.backend.item;

import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.jdbc.support.JdbcUtils;
import org.springframework.stereotype.Repository;
import tools.jackson.core.type.TypeReference;
import tools.jackson.databind.json.JsonMapper;

import java.util.LinkedHashMap;
import java.util.Map;

/** 상세 심부름꾼: 공고 종류에 맞는 상세 표에서 한 줄을 꺼낸다. 표마다 칸이 달라서 Map(이름표 → 값)에 담는다 */
@Repository
public class ItemDetailRepository {
    /** 공고 종류(item.source) → 상세 표 이름 */
    private static final Map<String, String> TABLES = Map.of(
            "policy", "policy",
            "recruit", "recruit",
            "training", "training",
            "culture", "culture_event",
            "housing_rent", "housing_rent",
            "housing_sale", "housing_sale");

    private final JdbcClient db;
    private final JsonMapper json;

    public ItemDetailRepository(JdbcClient db, JsonMapper json) {
        this.db = db;
        this.json = json;
    }

    public Map<String, Object> find(String source, String itemId) {
        String table = TABLES.get(source); // SQL에는 위에 적어 둔 표 이름만 들어간다
        if (table == null) throw new IllegalStateException("상세 표를 모르는 공고 종류: " + source);

        // row_to_json: DB가 한 줄을 통째로 JSON 글자로 바꿔 준다 (날짜·목록도 알아서)
        String row = db.sql("select row_to_json(t)::text from " + table + " t where item_id = :id")
                .param("id", itemId).query(String.class).optional().orElse("{}");

        Map<String, Object> detail = new LinkedHashMap<>(); // 넣은 순서를 지키는 Map
        json.readValue(row, new TypeReference<LinkedHashMap<String, Object>>() {})
                .forEach((name, value) -> detail.put(JdbcUtils.convertUnderscoreNameToPropertyName(name), value)); // plcy_nm → plcyNm
        detail.remove("itemId"); // 공통 내용에 이미 있음
        return detail;
    }
}
