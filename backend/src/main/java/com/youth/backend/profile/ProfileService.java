package com.youth.backend.profile;

import com.youth.backend.common.ApiException;
import com.youth.backend.common.ErrorCode;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.Set;

/** 실무자: 내 프로필 꺼내기, 통째로 바꿔 저장하기 */
@Service
public class ProfileService {
    private static final Set<String> SEOUL_GU = Set.of(
            "강남구", "강동구", "강북구", "강서구", "관악구", "광진구", "구로구", "금천구", "노원구",
            "도봉구", "동대문구", "동작구", "마포구", "서대문구", "서초구", "성동구", "성북구", "송파구",
            "양천구", "영등포구", "용산구", "은평구", "종로구", "중구", "중랑구");

    private final ProfileRepository profiles;

    public ProfileService(ProfileRepository profiles) {
        this.profiles = profiles;
    }

    public ProfileDto get(Long userId) {
        return ProfileDto.from(findOrEmpty(userId));
    }

    @Transactional
    public ProfileDto save(Long userId, ProfileDto dto) {
        // shortcut: 서울이 아닌 지역의 시·군·구 이름은 확인하지 않음, 서울 밖 공고까지 맞춰 줄 때 추가
        if ("서울".equals(dto.regionSido()) && dto.regionGu() != null && !SEOUL_GU.contains(dto.regionGu()))
            throw new ApiException(ErrorCode.INVALID_INPUT, "서울의 구 이름을 확인해 주세요.");

        UserProfile profile = findOrEmpty(userId);
        profile.replaceWith(dto);
        try {
            return ProfileDto.from(profiles.saveAndFlush(profile));
        } catch (DataIntegrityViolationException e) { // 저장 버튼을 두 번 눌러 첫 프로필이 동시에 만들어진 경우
            throw new ApiException(ErrorCode.VERSION_CONFLICT);
        }
    }

    /** 있으면 꺼내고, 아직 없으면 빈 프로필 (막 가입한 사람은 없는 게 정상이라 오류가 아님) */
    private UserProfile findOrEmpty(Long userId) {
        return profiles.findById(userId).orElseGet(() -> new UserProfile(userId));
    }
}
