package com.youth.backend.profile;

import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.util.List;

/** DB user_profile 표의 한 줄 = 회원 한 명의 프로필. 빈칸(null)은 "아직 모름" */
@Entity
@Table(name = "user_profile")
public class UserProfile {

    @Id
    private Long userId; // 회원 번호와 같은 번호를 쓴다 (회원 한 명에 프로필 하나)

    private LocalDate birthDate;
    private String gender;
    private String regionSido;
    private String regionGu;
    private String maritalStatus;
    private String schoolStatus;
    private String schoolType;
    private String major;
    private String jobStatus;
    private Boolean hasWorkHistory;
    private Integer careerMonths;
    private Long annualIncome;
    private String militaryStatus;
    private List<String> specialConditions;
    private List<String> interests;
    private boolean emailAlert;
    private OffsetDateTime updatedAt;

    protected UserProfile() { // JPA가 DB에서 읽어 올 때 쓰는 빈 생성자
    }

    public UserProfile(Long userId) {
        this.userId = userId;
    }

    /** 받은 내용으로 통째로 바꾼다. 안 보낸 칸은 빈칸이 된다 */
    void replaceWith(ProfileDto d) {
        this.birthDate = d.birthDate();
        this.gender = d.gender();
        this.regionSido = d.regionSido();
        this.regionGu = d.regionGu();
        this.maritalStatus = d.maritalStatus();
        this.schoolStatus = d.schoolStatus();
        this.schoolType = d.schoolType();
        this.major = d.major();
        this.jobStatus = d.jobStatus();
        this.hasWorkHistory = d.hasWorkHistory();
        this.careerMonths = d.careerMonths();
        this.annualIncome = d.annualIncome();
        this.militaryStatus = d.militaryStatus();
        this.specialConditions = d.specialConditions();
        this.interests = d.interests();
        this.emailAlert = Boolean.TRUE.equals(d.emailAlert());
        this.updatedAt = OffsetDateTime.now();
    }

    public LocalDate getBirthDate() { return birthDate; }
    public String getGender() { return gender; }
    public String getRegionSido() { return regionSido; }
    public String getRegionGu() { return regionGu; }
    public String getMaritalStatus() { return maritalStatus; }
    public String getSchoolStatus() { return schoolStatus; }
    public String getSchoolType() { return schoolType; }
    public String getMajor() { return major; }
    public String getJobStatus() { return jobStatus; }
    public Boolean getHasWorkHistory() { return hasWorkHistory; }
    public Integer getCareerMonths() { return careerMonths; }
    public Long getAnnualIncome() { return annualIncome; }
    public String getMilitaryStatus() { return militaryStatus; }
    public List<String> getSpecialConditions() { return specialConditions; }
    public List<String> getInterests() { return interests; }
    public boolean isEmailAlert() { return emailAlert; }
}
