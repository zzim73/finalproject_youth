package com.youth.backend.auth;

import com.youth.backend.auth.AuthDtos.LoginRequest;
import com.youth.backend.auth.AuthDtos.SignupRequest;
import com.youth.backend.common.ApiException;
import com.youth.backend.common.ErrorCode;
import com.youth.backend.user.User;
import com.youth.backend.user.UserRepository;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.Locale;

/** 실무자: 가입시켜도 되나, 비밀번호가 맞나 판단 */
@Service
public class AuthService {
    private final UserRepository users;
    private final PasswordEncoder encoder;
    private final String dummyHash; // 없는 이메일일 때도 비교하는 척 해서 응답 시간으로 가입 여부를 못 알게

    public AuthService(UserRepository users, PasswordEncoder encoder) {
        this.users = users;
        this.encoder = encoder;
        this.dummyHash = encoder.encode("dummy-password");
    }

    @Transactional
    public User signup(SignupRequest req) {
        String email = normalize(req.email());
        if (users.existsByEmail(email)) throw new ApiException(ErrorCode.EMAIL_TAKEN);
        try {
            return users.saveAndFlush(new User(email, req.nickname().strip(), encoder.encode(req.password())));
        } catch (DataIntegrityViolationException e) { // 같은 이메일로 동시에 두 번 가입한 경우
            throw new ApiException(ErrorCode.EMAIL_TAKEN);
        }
    }

    @Transactional
    public User login(LoginRequest req) {
        User user = users.findByEmail(normalize(req.email())).orElse(null);
        if (user == null) {
            encoder.matches(req.password(), dummyHash);
            throw new ApiException(ErrorCode.LOGIN_FAILED);
        }
        // 이메일이 틀리든 비밀번호가 틀리든 같은 오류: 어느 쪽이 틀렸는지 알려 주지 않음
        boolean ok = user.getPasswordHash() != null // 구글·카카오로만 가입한 사람은 비밀번호가 없음
                && encoder.matches(req.password(), user.getPasswordHash())
                && "ACTIVE".equals(user.getStatus());
        if (!ok) throw new ApiException(ErrorCode.LOGIN_FAILED);
        user.markLoggedIn(); // @Transactional 이라 끝날 때 자동 저장
        return user;
    }

    static String normalize(String email) {
        return email.strip().toLowerCase(Locale.ROOT);
    }
}
