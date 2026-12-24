package com.youth.backend.profile;

import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Past;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.PositiveOrZero;
import jakarta.validation.constraints.Size;

import java.time.LocalDate;
import java.util.List;

/**
 * 프로필을 주고받는 상자 (볼 때도 저장할 때도 같은 모양).
 * 빈칸(null)은 "아직 모름"이라 괜찮고, 값이 있으면 공고에 쓰인 말과 같아야 나중에 비교할 수 있다
 */
public record ProfileDto(
        @Past(message = "생년월일은 오늘보다 앞이어야 해요.") LocalDate birthDate,
        @Pattern(regexp = "남성|여성", message = "성별을 목록에서 골라 주세요.") String gender,
        @Pattern(regexp = "서울|부산|대구|인천|광주|대전|울산|세종|경기|강원|충북|충남|전북|전남|경북|경남|제주", message = "시·도를 목록에서 골라 주세요.") String regionSido,
        @Size(max = 20, message = "구 이름은 20자까지예요.") String regionGu, // 서울의 구는 ProfileService가 확인
        @Pattern(regexp = "미혼|기혼", message = "결혼 여부를 목록에서 골라 주세요.") String maritalStatus,

        @Pattern(regexp = "고졸 미만|고교 재학|고졸 예정|고교 졸업|대학 재학|대졸 예정|대학 졸업|석·박사|기타", message = "학력을 목록에서 골라 주세요.") String schoolStatus,
        @Pattern(regexp = "고등학교|전문대|일반대|대학원|해당 없음", message = "학교 종류를 목록에서 골라 주세요.") String schoolType,
        @Pattern(regexp = "인문계열|사회계열|상경계열|이학계열|공학계열|예체능계열|농산업계열|기타", message = "전공을 목록에서 골라 주세요.") String major,

        @Pattern(regexp = "미취업자|재직자|단기근로자|일용근로자|프리랜서|자영업자|\\(예비\\)창업자|영농종사자|기타", message = "취업 상태를 목록에서 골라 주세요.") String jobStatus,
        Boolean hasWorkHistory,
        @PositiveOrZero(message = "경력은 0개월 이상이어야 해요.") Integer careerMonths,
        @PositiveOrZero(message = "연소득은 0원 이상이어야 해요.") Long annualIncome,

        @Pattern(regexp = "해당 없음|입대 전|복무 중|전역|면제", message = "병역 상태를 목록에서 골라 주세요.") String militaryStatus,
        List<@NotNull(message = "특별 조건을 목록에서 골라 주세요.") @Pattern(regexp = "기초생활수급자|한부모가정|장애인|농업인|중소기업|지역인재", message = "특별 조건을 목록에서 골라 주세요.") String> specialConditions,
        List<@NotNull(message = "관심 분야를 목록에서 골라 주세요.") @Pattern(regexp = "일자리|주거|교육·훈련|금융·복지|문화|참여·교류", message = "관심 분야를 목록에서 골라 주세요.") String> interests,

        Boolean emailAlert) { // 직접 켠 사람만 받는다: 안 보내면 꺼짐

    static ProfileDto from(UserProfile p) {
        return new ProfileDto(
                p.getBirthDate(), p.getGender(), p.getRegionSido(), p.getRegionGu(), p.getMaritalStatus(),
                p.getSchoolStatus(), p.getSchoolType(), p.getMajor(),
                p.getJobStatus(), p.getHasWorkHistory(), p.getCareerMonths(), p.getAnnualIncome(),
                p.getMilitaryStatus(), p.getSpecialConditions(), p.getInterests(),
                p.isEmailAlert());
    }
}
