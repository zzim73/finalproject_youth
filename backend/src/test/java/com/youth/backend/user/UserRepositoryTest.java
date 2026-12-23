package com.youth.backend.user;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.transaction.annotation.Transactional;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

@SpringBootTest
@Transactional // 시험이 끝나면 넣은 줄을 되돌려서 DB에 남지 않는다
class UserRepositoryTest {

    @Autowired
    UserRepository users;

    @Test
    void 넣고_이메일로_꺼내기() {
        users.saveAndFlush(new User("repo-test@example.com", "테스트", "hash"));

        User found = users.findByEmail("repo-test@example.com").orElseThrow();
        assertNotNull(found.getUserId());
        assertEquals("테스트", found.getNickname());
        assertEquals("USER", found.getRole());
        assertTrue(users.existsByEmail("repo-test@example.com"));
    }
}
