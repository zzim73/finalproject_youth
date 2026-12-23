package com.youth.backend.common;

import jakarta.servlet.http.HttpServletResponse;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.HttpMethod;
import org.springframework.http.MediaType;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.config.annotation.web.configurers.AbstractHttpConfigurer;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.security.web.SecurityFilterChain;
import org.springframework.security.web.context.HttpSessionSecurityContextRepository;
import org.springframework.security.web.context.SecurityContextRepository;
import org.springframework.security.web.csrf.CsrfException;
import tools.jackson.databind.json.JsonMapper;

import java.io.IOException;

/** 경비원: 누가 어느 주소에 들어올 수 있는지 정한다 */
@Configuration
public class SecurityConfig {

    @Bean
    SecurityFilterChain filterChain(HttpSecurity http, SecurityContextRepository contexts, JsonMapper json) throws Exception {
        http
            .authorizeHttpRequests(a -> a
                .requestMatchers(HttpMethod.POST, "/api/auth/signup", "/api/auth/login").permitAll() // 로비: 누구나
                .requestMatchers(HttpMethod.GET, "/api/items/**").permitAll()                         // 공고 보기: 누구나
                .requestMatchers("/error").permitAll()
                .anyRequest().authenticated())                                                       // 나머지: 손목밴드 필요
            // 손목밴드(로그인 정보)는 세션에 보관
            .securityContext(s -> s.securityContextRepository(contexts))
            // CSRF: 쿠키 XSRF-TOKEN 값을 GET이 아닌 요청의 X-XSRF-TOKEN 헤더로 돌려보내야 통과 (팀 API 문서)
            .csrf(c -> c.spa())
            // Spring 기본 로그인 화면·팝업은 안 씀 (우리는 JSON API)
            .formLogin(AbstractHttpConfigurer::disable)
            .httpBasic(AbstractHttpConfigurer::disable)
            .logout(l -> l.logoutUrl("/api/auth/logout")
                .logoutSuccessHandler((req, res, auth) -> res.setStatus(HttpServletResponse.SC_NO_CONTENT)))
            // 막을 때도 우리 오류 양식으로 답장
            .exceptionHandling(e -> e
                .authenticationEntryPoint((req, res, ex) -> write(res, json, ErrorCode.LOGIN_REQUIRED))
                .accessDeniedHandler((req, res, ex) ->
                    write(res, json, ex instanceof CsrfException ? ErrorCode.CSRF_FAILED : ErrorCode.NOT_FOUND)));
        return http.build();
    }

    @Bean
    SecurityContextRepository securityContextRepository() {
        return new HttpSessionSecurityContextRepository();
    }

    /** 비밀번호 믹서기: 비밀번호를 되돌릴 수 없게 갈아서 저장 */
    @Bean
    PasswordEncoder passwordEncoder() {
        return new BCryptPasswordEncoder();
    }

    private static void write(HttpServletResponse res, JsonMapper json, ErrorCode code) throws IOException {
        res.setStatus(code.status.value());
        res.setContentType(MediaType.APPLICATION_JSON_VALUE);
        res.setCharacterEncoding("UTF-8");
        json.writeValue(res.getOutputStream(), GlobalExceptionHandler.body(code, code.message));
    }
}
