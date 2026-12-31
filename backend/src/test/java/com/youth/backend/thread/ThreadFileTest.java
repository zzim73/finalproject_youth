package com.youth.backend.thread;

import com.youth.backend.user.User;
import com.youth.backend.user.UserRepository;
import jakarta.persistence.EntityManager;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;
import org.springframework.test.web.servlet.request.RequestPostProcessor;
import org.springframework.transaction.annotation.Transactional;

import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.stream.Collectors;
import java.util.stream.Stream;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** 가상 인물의 값을 채워서 받아 본다. AI는 부르지 않고, DB는 끝나면 되돌린다 */
@SpringBootTest
@AutoConfigureMockMvc
@Transactional
class ThreadFileTest {
    static final String FORM = """
            {"applicantTypes":["대학생","청년"],"files":["신청서.hwpx","공고문.pdf","예전.hwp","깨짐.hwp"],
             "forms":[{"name":"신청서","types":[]},{"name":"재학 확인서","types":["대학생"]}],"fields":[
              {"fieldId":"f1","form":"신청서","label":"성명","fillBy":"USER","common":"성명"},
              {"fieldId":"f2","form":"신청서","label":"주소","fillBy":"USER","common":"주소"},
              {"fieldId":"f3","form":"신청서","label":"지원동기","fillBy":"AI","common":null},
              {"fieldId":"f4","form":"신청서","label":"주민등록번호","fillBy":"SELF","common":null},
              {"fieldId":"f5","form":"재학 확인서","label":"학교","fillBy":"USER","common":null},
              {"fieldId":"f6","form":"신청서","label":"생년월일","fillBy":"USER","common":"생년월일"}]}""";
    static final String SPOTS = """
            {"spots":[{"fieldId":"f1","file":1,"section":0,"paragraph":3,"start":5,"end":17},
             {"fieldId":"f3","file":1,"section":0,"paragraph":2},
             {"fieldId":"f4","file":1,"section":0,"paragraph":4,"start":3,"end":6},
             {"fieldId":"f5","file":1,"section":0,"paragraph":4,"start":11,"end":11},
             {"fieldId":"f1","file":3,"section":0,"paragraph":0},{"fieldId":"f1","file":4,"section":0,"paragraph":0}]}""";
    @TempDir static Path folder;

    @Autowired MockMvc mvc;
    @Autowired UserRepository users;
    @Autowired JdbcClient db;
    @Autowired EntityManager em;
    RequestPostProcessor me, other;
    long thread;

    @DynamicPropertySource
    static void settings(DynamicPropertyRegistry r) {
        r.add("thread.forms-dir", () -> folder.toString());
    }

    @BeforeEach
    void 승인한_스레드() throws Exception {
        Long id = users.saveAndFlush(new User("file-me@example.com", "시험", "hash")).getUserId();
        me = ThreadAnswerTest.loggedIn(id);
        other = ThreadAnswerTest.loggedIn(users.saveAndFlush(new User("file-other@example.com", "시험", "hash")).getUserId());
        thread = db.sql("insert into thread (user_id, thread_type, title, status) values (?, 'HOUSING', '시험', 'DONE') returning thread_id")
                .param(id).query(Long.class).single();
        Path place = Files.createDirectories(folder.resolve(thread + "/a"));
        HwpxFillerUnitTest.zip(place.resolve("1.hwpx"), HwpxFillerUnitTest.SECTION);
        Files.writeString(place.resolve("2.pdf"), "PDF");
        HwpConverterUnitTest.blank(place.resolve("3.hwp")); // 변환을 만들기 전에 올린 파일: 옆에 hwpx가 없다
        Files.writeString(place.resolve("4.hwp"), "깨짐");
        db.sql("insert into thread_doc (thread_id, version, doc_type, content, file_url) values (?, 1, 'FORM', ?, ?)").params(thread, FORM, thread + "/a").update();
        doc("ANSWERS", 1, "{\"applicantType\":\"청년\",\"common\":{\"성명\":\"김가상\",\"주소\":\"가상로 1\",\"생년월일\":\"\"},\"values\":{\"f5\":\"가상대\"}}");
        doc("DRAFT", 1, "{\"sections\":[{\"fieldId\":\"f3\",\"text\":\"예전 글\"}]}");
        doc("DRAFT", 2, "{\"sections\":[{\"fieldId\":\"f3\",\"text\":\"최근 글\"}]}");
        doc("SPOTS", 1, SPOTS);
    }

    void doc(String type, int version, String content) {
        db.sql("insert into thread_doc (thread_id, version, doc_type, content) values (?, ?, ?, ?)").params(thread, version, type, content).update();
    }

    ResultActions call(RequestPostProcessor who, String path) throws Exception {
        return mvc.perform(get("/api/threads/" + thread + "/files" + path).with(who));
    }

    @Test
    void 받을_수_있는_파일과_못_채운_칸을_알려_준다() throws Exception {
        call(me, "").andExpect(status().isOk()).andExpect(jsonPath("$.status").value("DONE"))
                .andExpect(jsonPath("$.files[0].ready").value(true)).andExpect(jsonPath("$.files[0].name").value("신청서.hwpx"))
                .andExpect(jsonPath("$.files[0].filled").value(2))
                .andExpect(jsonPath("$.files[0].replaced.length()").value(0)).andExpect(jsonPath("$.retry").value(false))
                .andExpect(jsonPath("$.files[1].ready").value(false)) // PDF
                .andExpect(jsonPath("$.files[2].ready").value(true))
                .andExpect(jsonPath("$.files[3].ready").value(false)).andExpect(jsonPath("$.files[3].message").isNotEmpty())
                // 고르지 않은 유형의 서식(f5)과 직접 작성할 칸(f4)은 나오지 않는다
                .andExpect(jsonPath("$.left.length()").value(2))
                .andExpect(jsonPath("$.left[0].label").value("주소")).andExpect(jsonPath("$.left[0].why").value("NO_SPOT"))
                .andExpect(jsonPath("$.left[1].label").value("생년월일")).andExpect(jsonPath("$.left[1].why").value("NO_VALUE"));
    }

    @Test
    void 값과_최근_초안을_채운_파일을_받는다() throws Exception {
        var response = call(me, "/1").andExpect(status().isOk()).andReturn().getResponse();
        assertThat(response.getContentType()).isEqualTo("application/hwp+zip");
        assertThat(URLDecoder.decode(response.getHeader("Content-Disposition"), StandardCharsets.UTF_8)).startsWith("attachment").contains("신청서_작성.hwpx");
        String xml = HwpxFillerUnitTest.read(response.getContentAsByteArray()).get("Contents/section0.xml").replaceAll("<[^>]*>", "");
        assertThat(xml).contains("성명최근 글", "성명 : 김가상").endsWith("주소:   전화번호:").doesNotContain("예전 글", "가상대");

        byte[] converted = call(me, "/3").andExpect(status().isOk()).andReturn().getResponse().getContentAsByteArray();
        assertThat(HwpxFillerUnitTest.read(converted).get("Contents/section0.xml")).contains("김가상");
    }

    /** 프로필과 다른 스레드에 값이 있어도, 이 스레드에 저장하지 않은 값은 승인한 파일에 넣지 않는다 */
    @Test
    void 승인할_때_없던_값은_파일에_넣지_않는다() throws Exception {
        Long myId = db.sql("select user_id from thread where thread_id = ?").param(thread).query(Long.class).single();
        db.sql("insert into user_profile (user_id, birth_date, gender, email_alert, updated_at) values (?, '2000-01-02', '여성', false, now())").param(myId).update();
        long later = db.sql("insert into thread (user_id, thread_type, title, status) values (?, 'POLICY', '나중 문서', 'OPEN') returning thread_id")
                .param(myId).query(Long.class).single();
        db.sql("insert into thread_doc (thread_id, version, doc_type, content) values (?, 1, 'ANSWERS', ?)")
                .params(later, "{\"common\":{\"성명\":\"다른이름\",\"주소\":\"다른 주소\"}}").update();
        db.sql("update thread_doc set content = ? where thread_id = ? and doc_type = 'ANSWERS'").params("{\"applicantType\":\"청년\",\"common\":{}}", thread).update();
        em.clear();

        call(me, "").andExpect(jsonPath("$.files[0].filled").value(1)) // 초안만 들어간다
                .andExpect(jsonPath("$.left[?(@.why == 'NO_VALUE')].label").value(org.hamcrest.Matchers.contains("성명", "주소", "생년월일")));
        assertThat(text()).contains("최근 글").doesNotContain("다른이름", "다른 주소");
    }

    @Test
    void 안내_글은_쓸_글이_모두_있을_때만_지운다() throws Exception {
        HwpxFillerUnitTest.zip(folder.resolve(thread + "/a/1.hwpx"), HwpxFillerUnitTest.GUIDE, HwpxFillerUnitTest.HEADER);
        String form = "{\"files\":[\"신청서.hwpx\"],\"fields\":[{\"fieldId\":\"f3\",\"label\":\"지원동기\",\"fillBy\":\"AI\"},{\"fieldId\":\"f7\",\"label\":\"계획\",\"fillBy\":\"AI\"}]}";
        db.sql("update thread_doc set content = ? where thread_id = ? and doc_type = 'FORM'").params(form, thread).update();
        String spot = "{\"fieldId\":\"%s\",\"file\":1,\"section\":0,\"paragraph\":2,\"was\":\"" + HwpxFillerUnitTest.WAS + "\"}";
        db.sql("update thread_doc set content = ? where thread_id = ? and doc_type = 'SPOTS'")
                .params("{\"spots\":[" + spot.formatted("f3") + "," + spot.formatted("f7") + "]}", thread).update();
        // f7의 글이 없어서 f3도 쓰지 않고 안내를 남긴다
        call(me, "").andExpect(jsonPath("$.files[0].ready").value(false)).andExpect(jsonPath("$.left[0].why").value("NO_SPOT")).andExpect(jsonPath("$.left[1].why").value("NO_VALUE"));

        doc("DRAFT", 3, "{\"sections\":[{\"fieldId\":\"f3\",\"text\":\"동기 글\"},{\"fieldId\":\"f7\",\"text\":\"계획 글\"}]}");
        em.clear();
        call(me, "").andExpect(jsonPath("$.files[0].filled").value(2)).andExpect(jsonPath("$.left.length()").value(0))
                .andExpect(jsonPath("$.files[0].replaced[0]").value("지원동기")).andExpect(jsonPath("$.files[0].replaced[1]").value("계획"));
        String xml = HwpxFillerUnitTest.read(call(me, "/1").andExpect(status().isOk()).andReturn().getResponse().getContentAsByteArray()).get("Contents/section0.xml");
        assertThat(xml.replaceAll("<[^>]*>", "|").replaceAll("\\|+", "|")).contains("|지원동기|[지원동기]|동기 글|[계획]|계획 글|").doesNotContain("자유롭게");
    }

    /** 안내 글이 든 한 자리에 ids를 차례로 묶는다 */
    void guide(String fields, String... ids) throws Exception {
        HwpxFillerUnitTest.zip(folder.resolve(thread + "/a/1.hwpx"), HwpxFillerUnitTest.GUIDE, HwpxFillerUnitTest.HEADER);
        db.sql("update thread_doc set content = ? where thread_id = ? and doc_type = 'FORM'").params("""
                {"applicantTypes":["대학생","청년"],"files":["신청서.hwpx"],"forms":[{"name":"신청서","types":[]},{"name":"재학 확인서","types":["대학생"]}],"fields":[%s]}"""
                .formatted(fields), thread).update();
        String spots = Stream.of(ids).map(id -> "{\"fieldId\":\"%s\",\"file\":1,\"section\":0,\"paragraph\":2,\"was\":\"%s\"}".formatted(id, HwpxFillerUnitTest.WAS))
                .collect(Collectors.joining(","));
        db.sql("update thread_doc set content = ? where thread_id = ? and doc_type = 'SPOTS'").params("{\"spots\":[" + spots + "]}", thread).update();
        em.clear();
    }

    /** 채운 파일의 글자. 꼬리표마다 |로 나눈다 */
    String text() throws Exception {
        return HwpxFillerUnitTest.read(call(me, "/1").andExpect(status().isOk()).andReturn().getResponse().getContentAsByteArray())
                .get("Contents/section0.xml").replaceAll("<[^>]*>", "|").replaceAll("\\|+", "|");
    }

    static final String MUST = "{\"fieldId\":\"f3\",\"form\":\"신청서\",\"label\":\"지원동기\",\"fillBy\":\"AI\",\"when\":\"항상\"}";

    @Test
    void 한_자리에_묶인_다른_유형의_칸과_비워도_되는_칸은_빼고_채운다() throws Exception {
        guide(MUST + """
                ,{"fieldId":"f5","form":"재학 확인서","label":"학업 계획","fillBy":"AI","when":"항상"},
                {"fieldId":"f4","form":"신청서","label":"서명","fillBy":"SELF","when":"항상"},
                {"fieldId":"f7","form":"신청서","label":"수상 경력","fillBy":"AI","when":"조건"},
                {"fieldId":"f8","form":"신청서","label":"하고 싶은 말","fillBy":"AI","when":"선택"}""", "f5", "f4", "f3", "f7", "f8");
        call(me, "").andExpect(jsonPath("$.files[0].filled").value(1))
                .andExpect(jsonPath("$.files[0].replaced.length()").value(1)).andExpect(jsonPath("$.files[0].replaced[0]").value("지원동기"))
                .andExpect(jsonPath("$.left.length()").value(2)) // 비운 칸은 자리가 아니라 값이 없다고 알린다
                .andExpect(jsonPath("$.left[0].fieldId").value("f7")).andExpect(jsonPath("$.left[0].why").value("NO_VALUE"))
                .andExpect(jsonPath("$.left[1].fieldId").value("f8")).andExpect(jsonPath("$.left[1].why").value("NO_VALUE"));
        assertThat(text()).contains("|지원동기|최근 글|").doesNotContain("자유롭게", "수상 경력", "하고 싶은 말", "학업 계획");
    }

    @Test
    void 비워도_되는_칸만_묶였고_모두_비었으면_안내_글을_남긴다() throws Exception {
        guide("{\"fieldId\":\"f7\",\"form\":\"신청서\",\"label\":\"수상 경력\",\"fillBy\":\"AI\",\"when\":\"선택\"}", "f7");
        call(me, "").andExpect(jsonPath("$.files[0].ready").value(false)).andExpect(jsonPath("$.left[0].why").value("NO_VALUE"));
    }

    @Test
    void 같은_칸이_한_자리에_두_번_있어도_한_번만_쓴다() throws Exception {
        guide(MUST, "f3", "f3");
        call(me, "").andExpect(jsonPath("$.files[0].filled").value(1)).andExpect(jsonPath("$.files[0].replaced.length()").value(1));
        assertThat(text()).contains("|지원동기|최근 글|").doesNotContain("[지원동기]").containsOnlyOnce("최근 글");

        doc("DRAFT", 3, "{\"sections\":[{\"fieldId\":\"f3\",\"text\":\"동기 글\"},{\"fieldId\":\"f7\",\"text\":\"계획 글\"}]}");
        guide(MUST + ",{\"fieldId\":\"f7\",\"form\":\"신청서\",\"label\":\"계획\",\"fillBy\":\"AI\",\"when\":\"항상\"}", "f7", "f3", "f7");
        assertThat(text()).contains("|[계획]|계획 글|").containsOnlyOnce("계획 글").containsOnlyOnce("동기 글").containsSubsequence("계획 글", "동기 글");
    }

    @Test
    void 승인_전이거나_남의_것이거나_채울_수_없으면_주지_않는다() throws Exception {
        call(other, "").andExpect(status().isNotFound());
        call(other, "/1").andExpect(status().isNotFound());
        mvc.perform(get("/api/threads/" + thread + "/files/1")).andExpect(status().isUnauthorized());
        call(me, "/0").andExpect(status().isNotFound());
        call(me, "/5").andExpect(status().isNotFound());
        call(me, "/2").andExpect(status().isBadRequest());
        call(me, "/4").andExpect(status().isBadRequest());

        db.sql("update thread set status = 'OPEN' where thread_id = ?").param(thread).update();
        em.clear(); // 앞에서 읽어 둔 것을 버리고 새로 읽게 한다
        call(me, "").andExpect(status().isOk()).andExpect(jsonPath("$.status").value("OPEN"));
        call(me, "/1").andExpect(status().isBadRequest()).andExpect(jsonPath("$.message").value("내용을 확인하고 승인한 뒤에 받을 수 있어요."));
    }

    @Test
    void 자리를_찾기_전이거나_원본이_없으면_까닭을_알려_준다() throws Exception {
        db.sql("delete from thread_doc where thread_id = ? and doc_type = 'SPOTS'").param(thread).update();
        db.sql("update thread set status = 'OPEN' where thread_id = ?").param(thread).update();
        call(me, "").andExpect(status().isOk()).andExpect(jsonPath("$.files[0].ready").value(false))
                .andExpect(jsonPath("$.files[0].message").value("승인하면 양식에서 채울 자리를 찾아요."));
        db.sql("update thread_doc set file_url = null where thread_id = ? and doc_type = 'FORM'").param(thread).update();
        em.clear();
        call(me, "").andExpect(status().isOk()).andExpect(jsonPath("$.files[0].message").value("보관한 원본이 없어요. 양식을 다시 올려 주세요."));
        db.sql("delete from thread_doc where thread_id = ?").param(thread).update();
        call(me, "").andExpect(status().isBadRequest());
    }
}
