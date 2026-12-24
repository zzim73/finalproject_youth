package com.youth.backend.item;

import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

import java.time.LocalDate;
import java.util.List;

/** DB item 표의 한 줄 = 공고 하나의 공통 내용. 넣고 고치는 건 analysis/load.py가 하고, Spring은 읽기만 한다 */
@Entity
@Table(name = "item")
public class Item {

    @Id
    private String itemId; // 예: policy:20240109005400100001

    private String source;
    private String category;
    private String title;
    private String org;
    private String summary;
    private List<String> regionSido;
    private List<String> regionGu;
    private Integer ageMin;
    private Integer ageMax;
    private LocalDate applyStart;
    private LocalDate applyEnd;
    private boolean alwaysOpen;
    private String cashType;
    private String url;
    private List<String> tags;
    private boolean isActive;

    protected Item() { // JPA가 DB에서 읽어 올 때 쓰는 빈 생성자
    }

    public String getItemId() { return itemId; }
    public String getSource() { return source; }
    public String getCategory() { return category; }
    public String getTitle() { return title; }
    public String getOrg() { return org; }
    public String getSummary() { return summary; }
    public List<String> getRegionSido() { return regionSido; }
    public List<String> getRegionGu() { return regionGu; }
    public Integer getAgeMin() { return ageMin; }
    public Integer getAgeMax() { return ageMax; }
    public LocalDate getApplyStart() { return applyStart; }
    public LocalDate getApplyEnd() { return applyEnd; }
    public boolean isAlwaysOpen() { return alwaysOpen; }
    public String getCashType() { return cashType; }
    public String getUrl() { return url; }
    public List<String> getTags() { return tags; }
    public boolean isActive() { return isActive; }
}
