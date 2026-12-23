package com.youth.backend.auth;

import com.youth.backend.auth.AuthDtos.LoginRequest;
import com.youth.backend.auth.AuthDtos.LoginResponse;
import com.youth.backend.auth.AuthDtos.MeResponse;
import com.youth.backend.auth.AuthDtos.SignupRequest;
import com.youth.backend.common.ApiException;
import com.youth.backend.common.ErrorCode;
import com.youth.backend.user.User;
import com.youth.backend.user.UserRepository;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import jakarta.validation.Valid;
import org.springframework.http.HttpStatus;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.web.context.SecurityContextRepository;
import org.springframework.web.bind.annotation.*;

import java.util.List;

/** 창구: 주소를 받고 실무자(AuthService)에게 넘긴다. 로그아웃은 SecurityConfig가 처리 */
@RestController
@RequestMapping("/api")
public class AuthController {
    private final AuthService auth;
    private final UserRepository users;
    private final SecurityContextRepository contexts;

    public AuthController(AuthService auth, UserRepository users, SecurityContextRepository contexts) {
        this.auth = auth;
        this.users = users;
        this.contexts = contexts;
    }

    @PostMapping("/auth/signup")
    @ResponseStatus(HttpStatus.CREATED)
    public LoginResponse signup(@Valid @RequestBody SignupRequest req) {
        User u = auth.signup(req);
        return new LoginResponse(u.getUserId(), u.getNickname());
    }

    @PostMapping("/auth/login")
    public LoginResponse login(@Valid @RequestBody LoginRequest req, HttpServletRequest http, HttpServletResponse res) {
        User u = auth.login(req);
        if (http.getSession(false) != null) http.changeSessionId(); // 로그인 전 세션 번호를 남이 알고 있어도 못 쓰게
        // 손목밴드 채우기: 회원 번호를 세션에 보관
        var token = UsernamePasswordAuthenticationToken.authenticated(
                u.getUserId(), null, List.of(new SimpleGrantedAuthority("ROLE_" + u.getRole())));
        var context = SecurityContextHolder.createEmptyContext();
        context.setAuthentication(token);
        SecurityContextHolder.setContext(context);
        contexts.saveContext(context, http, res);
        return new LoginResponse(u.getUserId(), u.getNickname());
    }

    @GetMapping("/me")
    public MeResponse me(@AuthenticationPrincipal Long userId) {
        User u = users.findById(userId).orElseThrow(() -> new ApiException(ErrorCode.LOGIN_REQUIRED));
        return new MeResponse(u.getUserId(), u.getNickname(), u.getEmail(), users.hasProfile(userId));
    }
}
