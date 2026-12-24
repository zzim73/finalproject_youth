package com.youth.backend.profile;

import com.youth.backend.user.User;
import com.youth.backend.user.UserRepository;
import jakarta.persistence.EntityManager;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.http.MediaType;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;
import org.springframework.test.web.servlet.request.RequestPostProcessor;
import org.springframework.transaction.annotation.Transactional;

import java.util.List;

import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.authentication;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.csrf;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** 시험용 회원 두 명으로 프로필을 저장하고 꺼내 본 뒤 되돌린다(@Transactional) */
@SpringBootTest
@AutoConfigureMockMvc
@Transactional
class ProfileApiTest {
    @Autowired MockMvc mvc;
    @Autowired UserRepository users;
    @Autowired EntityManager em;
    RequestPostProcessor me, other;

    static final String FULL = """
            {"birthDate":"2000-03-01","gender":"여성","regionSido":"서울","regionGu":"마포구","maritalStatus":"미혼",
             "schoolStatus":"대학 졸업","schoolType":"일반대","major":"공학계열",
             "jobStatus":"(예비)창업자","hasWorkHistory":true,"careerMonths":6,"annualIncome":24000000,
             "militaryStatus":"해당 없음","specialConditions":["한부모가정"],"interests":["주거","교육·훈련"],"emailAlert":true}""";

    @BeforeEach
    void 회원_두_명() {
        me = loggedIn("profile-me@example.com");
        other = loggedIn("profile-other@example.com");
    }

    RequestPostProcessor loggedIn(String email) {
        Long id = users.saveAndFlush(new User(email, "시험", "hash")).getUserId();
        return authentication(UsernamePasswordAuthenticationToken.authenticated(id, null, List.of()));
    }

    ResultActions save(String body) throws Exception {
        return mvc.perform(put("/api/me/profile").with(me).with(csrf()).contentType(MediaType.APPLICATION_JSON).content(body));
    }

    @Test
    void 저장하고_꺼내고_통째로_바꾸기() throws Exception {
        // 아직 없으면 오류가 아니라 빈 프로필. 보기만 해서는 DB에 생기지 않음
        mvc.perform(get("/api/me/profile").with(me)).andExpect(status().isOk())
                .andExpect(jsonPath("$.birthDate").isEmpty())
                .andExpect(jsonPath("$.emailAlert").value(false));
        mvc.perform(get("/api/me").with(me)).andExpect(jsonPath("$.hasProfile").value(false));

        save(FULL).andExpect(status().isOk());
        em.clear(); // JPA가 기억해 둔 것을 지워서 진짜 DB에서 다시 읽게
        mvc.perform(get("/api/me/profile").with(me)).andExpect(status().isOk())
                .andExpect(jsonPath("$.birthDate").value("2000-03-01"))
                .andExpect(jsonPath("$.regionGu").value("마포구"))
                .andExpect(jsonPath("$.jobStatus").value("(예비)창업자"))
                .andExpect(jsonPath("$.annualIncome").value(24000000))
                .andExpect(jsonPath("$.interests[1]").value("교육·훈련"))
                .andExpect(jsonPath("$.emailAlert").value(true));
        mvc.perform(get("/api/me").with(me)).andExpect(jsonPath("$.hasProfile").value(true));

        // 다른 회원에게는 안 보임
        mvc.perform(get("/api/me/profile").with(other)).andExpect(status().isOk())
                .andExpect(jsonPath("$.annualIncome").isEmpty());

        // 구만 보내면 나머지는 빈칸, 메일 알림은 꺼짐
        save("{\"regionSido\":\"서울\",\"regionGu\":\"중구\"}").andExpect(status().isOk())
                .andExpect(jsonPath("$.regionGu").value("중구"))
                .andExpect(jsonPath("$.annualIncome").isEmpty())
                .andExpect(jsonPath("$.emailAlert").value(false));
    }

    @Test
    void 목록에_없는_값은_400() throws Exception {
        String[][] bads = {
                {"{\"jobStatus\":\"백수\"}", "취업 상태를 목록에서 골라 주세요."},
                {"{\"interests\":[\"주거\",\"정책\"]}", "관심 분야를 목록에서 골라 주세요."},
                {"{\"interests\":[null]}", "관심 분야를 목록에서 골라 주세요."},
                {"{\"regionSido\":\"서울\",\"regionGu\":\"해운대구\"}", "서울의 구 이름을 확인해 주세요."},
                {"{\"birthDate\":\"2999-01-01\"}", "생년월일은 오늘보다 앞이어야 해요."},
                {"{\"annualIncome\":-1}", "연소득은 0원 이상이어야 해요."},
                {"{\"birthDate\":\"어제\"}", "입력값을 확인해 주세요."}};
        for (String[] bad : bads)
            save(bad[0]).andExpect(status().isBadRequest()).andExpect(jsonPath("$.message").value(bad[1]));
    }

    @Test
    void 로그인이나_CSRF가_없으면_막힘() throws Exception {
        mvc.perform(get("/api/me/profile")).andExpect(status().isUnauthorized());
        mvc.perform(put("/api/me/profile").with(csrf()).contentType(MediaType.APPLICATION_JSON).content(FULL))
                .andExpect(status().isUnauthorized());
        mvc.perform(put("/api/me/profile").with(me).contentType(MediaType.APPLICATION_JSON).content(FULL))
                .andExpect(status().isForbidden());
    }
}
