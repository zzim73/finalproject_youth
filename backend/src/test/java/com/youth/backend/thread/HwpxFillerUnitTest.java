package com.youth.backend.thread;

import com.youth.backend.thread.HwpxFiller.Write;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;
import java.util.zip.ZipOutputStream;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

/** HWPX 빈자리에 값 쓰기. DB와 Python 없이 본다 */
class HwpxFillerUnitTest {
    // 문단 번호: 0 표를 담은 문단, 1 "성명" 칸, 2 빈 칸, 3 이모지가 앞에 있는 줄, 4 빈자리가 두 개인 줄
    static final String SECTION = """
            <?xml version="1.0" encoding="UTF-8" standalone="yes"?><hs:sec xmlns:hs="urn:s" xmlns:hp="urn:p"><hp:p><hp:run charPrIDRef="1"><hp:tbl>\
            <hp:tr><hp:tc><hp:subList><hp:p><hp:run charPrIDRef="2"><hp:t>성명</hp:t></hp:run></hp:p></hp:subList></hp:tc>\
            <hp:tc><hp:subList><hp:p><hp:run charPrIDRef="3"/><hp:linesegarray><hp:lineseg/></hp:linesegarray></hp:p></hp:subList></hp:tc></hp:tr></hp:tbl></hp:run></hp:p>\
            <hp:p><hp:run charPrIDRef="4"><hp:t>😀성명 :  </hp:t></hp:run><hp:run charPrIDRef="5"><hp:t>          (서명)</hp:t></hp:run><hp:linesegarray/></hp:p>\
            <hp:p><hp:run><hp:t>주소:   전화번호:</hp:t></hp:run></hp:p></hs:sec>""";
    // 안내 글이 든 칸: 문단 1(칸 이름), 2~4(안내, 빈 줄, 예시), 5(밑줄 빈자리)
    static final String GUIDE = """
            <?xml version="1.0" encoding="UTF-8" standalone="yes"?><hs:sec xmlns:hs="urn:s" xmlns:hp="urn:p"><hp:p><hp:run charPrIDRef="0"><hp:tbl>\
            <hp:tr><hp:tc><hp:subList><hp:p><hp:run charPrIDRef="0"><hp:t>지원동기</hp:t></hp:run></hp:p></hp:subList></hp:tc>\
            <hp:tc><hp:subList><hp:p><hp:run charPrIDRef="1"><hp:t>자유롭게 </hp:t></hp:run><hp:run charPrIDRef="1"><hp:t>기술</hp:t></hp:run><hp:linesegarray/></hp:p>\
            <hp:p><hp:run charPrIDRef="1"/></hp:p><hp:p><hp:run charPrIDRef="1"><hp:t>예) 이사</hp:t></hp:run></hp:p></hp:subList></hp:tc></hp:tr></hp:tbl></hp:run></hp:p>\
            <hp:p><hp:run charPrIDRef="0"><hp:t>성명 : ____ (서명)</hp:t></hp:run></hp:p></hs:sec>""";
    static final String WAS = "4c161b180f4fc270a2c21a4345e3e50a1f4d2eff98d7e3a98002bc64c3cd5725";
    static final String HEADER = """
            <?xml version="1.0" encoding="UTF-8" standalone="yes"?><hh:head xmlns:hh="urn:h"><hh:charProperties itemCnt="2"><hh:charPr id="0" textColor="#000000"/>\
            <hh:charPr id="1" height="1100" textColor="#0000FF"><hh:italic/><hh:bold/></hh:charPr></hh:charProperties></hh:head>""";
    @TempDir Path folder;

    static void zip(Path to, String section) throws IOException {
        zip(to, section, "<a/>");
    }

    static void zip(Path to, String section, String header) throws IOException {
        try (var zip = new ZipOutputStream(Files.newOutputStream(to))) {
            for (var e : List.of(Map.entry("mimetype", "application/hwp+zip"), Map.entry("Contents/section0.xml", section), Map.entry("Contents/header.xml", header))) {
                zip.putNextEntry(new ZipEntry(e.getKey()));
                zip.write(e.getValue().getBytes(StandardCharsets.UTF_8));
                zip.closeEntry();
            }
        }
    }

    static Map<String, String> read(byte[] file) throws IOException {
        Map<String, String> out = new LinkedHashMap<>();
        try (var zip = new ZipInputStream(new ByteArrayInputStream(file))) {
            for (ZipEntry e; (e = zip.getNextEntry()) != null; ) out.put(e.getName(), new String(zip.readAllBytes(), StandardCharsets.UTF_8));
        }
        return out;
    }

    Path sample() throws IOException {
        Path p = folder.resolve("1.hwpx");
        zip(p, SECTION);
        return p;
    }

    @Test
    void 빈_칸에_줄을_나눠_쓰고_다른_곳은_그대로_둔다() throws Exception {
        Path form = sample();
        byte[] before = Files.readAllBytes(form);
        var got = HwpxFiller.fill(form, List.of(new Write(0, 2, null, null, "첫 줄 <b>&\u0001\r\n둘째 줄 😀")));

        assertThat(got.done()).hasSize(1);
        var files = read(got.file());
        assertThat(files.keySet()).containsExactly("mimetype", "Contents/section0.xml", "Contents/header.xml");
        assertThat(got.file()[8]).isZero(); // 첫 파일인 mimetype은 압축하지 않는다
        String xml = files.get("Contents/section0.xml");
        // 쓴 문단만 바뀌고 줄 배치 정보는 지워진다. 나머지 글자는 원본과 같다
        String want = SECTION.replace("<hp:run charPrIDRef=\"3\"/><hp:linesegarray><hp:lineseg/></hp:linesegarray>",
                "<hp:run charPrIDRef=\"3\"><hp:t>첫 줄 &lt;b&gt;&amp;<hp:lineBreak/>둘째 줄 😀</hp:t></hp:run>");
        assertThat(xml.replace("&#128512;", "😀")).isEqualTo(want);
        assertThat(Files.readAllBytes(form)).isEqualTo(before);
    }

    @Test
    void 줄_안의_빈자리에는_띄어쓰기만_바꿔_쓴다() throws Exception {
        var got = HwpxFiller.fill(sample(), List.of(
                new Write(0, 3, 5, 17, "김가상"), // 글자 묶음 두 개에 걸친 빈자리. 이모지는 한 글자로 센다
                new Write(0, 4, 3, 6, "가상로\n1"), new Write(0, 4, 11, 11, "010")));
        assertThat(got.done()).hasSize(3);
        String xml = read(got.file()).get("Contents/section0.xml").replaceAll("<[^>]*>", "").replace("&#128512;", "😀");
        assertThat(xml).contains("😀성명 : 김가상     (서명)").endsWith("주소: 가상로 1  전화번호: 010");
    }

    @Test
    void 안내_글을_지우고_보통_글자로_쓴다() throws Exception {
        Path form = folder.resolve("1.hwpx");
        zip(form, GUIDE, HEADER);
        var got = HwpxFiller.fill(form, List.of(new Write(0, 2, null, null, "첫 줄\n둘째 줄", WAS), new Write(0, 5, 5, 10, "김가상")));
        assertThat(got.done()).hasSize(2);
        var files = read(got.file());
        // 안내가 든 문단은 하나로 줄고, 그 뒤의 자리는 밀리지 않는다
        assertThat(files.get("Contents/section0.xml"))
                .contains("<hp:subList><hp:p><hp:run charPrIDRef=\"2\"><hp:t>첫 줄<hp:lineBreak/>둘째 줄</hp:t></hp:run><hp:run charPrIDRef=\"1\"/></hp:p></hp:subList>")
                .contains("지원동기").contains("김가상").contains("(서명)").doesNotContain("자유롭게", "예) 이사", "_");
        assertThat(files.get("Contents/header.xml")).isEqualTo(HEADER.replace("itemCnt=\"2\"", "itemCnt=\"3\"").replace("</hh:charProperties>",
                "<hh:charPr height=\"1100\" id=\"2\" textColor=\"#000000\"><hh:bold/></hh:charPr></hh:charProperties>").replace("id=\"1\" height=\"1100\"", "height=\"1100\" id=\"1\""));
    }

    @Test
    void 줄_간격이_글자보다_좁게_고정된_칸만_넓힌다() throws Exception {
        Path form = folder.resolve("1.hwpx");
        String pr = "<hh:paraPr id=\"%s\"><hh:lineSpacing type=\"%s\" value=\"%s\"/></hh:paraPr>";
        String header = HEADER.replace("</hh:head>", "<hh:paraProperties itemCnt=\"2\">" + pr.formatted(7, "FIXED", 416) + pr.formatted(8, "FIXED", 1800) + "</hh:paraProperties></hh:head>");
        for (var c : List.of(Map.entry("7", "9"), Map.entry("8", "8"))) { // 글자는 11pt. 4pt로 고정된 칸만 새 모양(9)을 쓴다
            String section = GUIDE.replace("<hp:p><hp:run charPrIDRef=\"1\"><hp:t>자유롭게", "<hp:p paraPrIDRef=\"" + c.getKey() + "\"><hp:run charPrIDRef=\"1\"><hp:t>자유롭게");
            zip(form, section, header);
            var files = read(HwpxFiller.fill(form, List.of(new Write(0, 2, null, null, "여러 줄이 되는 초안", WAS))).file());
            assertThat(files.get("Contents/section0.xml")).contains("<hp:p paraPrIDRef=\"" + c.getValue() + "\"><hp:run charPrIDRef=\"2\"><hp:t>여러 줄이 되는 초안");
            assertThat(files.get("Contents/header.xml")).contains(pr.formatted(7, "FIXED", 416), pr.formatted(8, "FIXED", 1800)); // 원래 모양은 그대로다
            assertThat(files.get("Contents/header.xml").contains(pr.formatted(9, "PERCENT", 160))).isEqualTo(c.getKey().equals("7"));
        }
    }

    @Test
    void 쓰지_않은_안내_글도_줄이_겹치는_두_줄이면_넓힌다() throws Exception {
        Path form = folder.resolve("1.hwpx");
        String header = HEADER.replace("</hh:head>", "<hh:paraProperties itemCnt=\"1\"><hh:paraPr id=\"7\"><hh:lineSpacing type=\"FIXED\" value=\"416\"/></hh:paraPr></hh:paraProperties></hh:head>");
        String line = "<hp:p paraPrIDRef=\"%s\"><hp:run charPrIDRef=\"1\"><hp:t>%s</hp:t></hp:run>%s</hp:p>", one = "<hp:lineseg/>", array = "<hp:linesegarray>%s</hp:linesegarray>";
        String two = line.formatted(7, "두 줄짜리 안내", array.formatted(one + one)), single = line.formatted(7, "한 줄", array.formatted(one));
        String section = GUIDE.replace("</hs:sec>", two + single + "</hs:sec>");
        zip(form, section, header);
        var files = read(HwpxFiller.fill(form, List.of(new Write(0, 5, 5, 10, "김가상"))).file());
        assertThat(files.get("Contents/section0.xml")).contains(line.formatted(8, "두 줄짜리 안내", ""), single, "김가상");
        assertThat(files.get("Contents/header.xml")).contains("<hh:paraPr id=\"8\"><hh:lineSpacing type=\"PERCENT\" value=\"160\"/></hh:paraPr>");
    }

    @Test
    void 안내_글이_달라졌거나_다른_칸이면_지우지_않는다() throws Exception {
        Path form = folder.resolve("1.hwpx");
        zip(form, GUIDE, HEADER);
        var got = HwpxFiller.fill(form, List.of(new Write(0, 2, null, null, "값", "다른 지문"), new Write(0, 3, null, null, "첫 문단이 아님", WAS),
                new Write(0, 1, null, null, "칸 이름", WAS), new Write(0, 5, null, null, "표 밖", WAS), new Write(0, 2, null, null, " ", WAS)));
        assertThat(got.done()).isEmpty();
        assertThat(read(got.file()).get("Contents/section0.xml")).isEqualTo(GUIDE);
        assertThat(read(got.file()).get("Contents/header.xml")).isEqualTo(HEADER);
        zip(form, GUIDE); // 글자 모양을 모르면 색이 남으므로 그대로 둔다
        assertThat(HwpxFiller.fill(form, List.of(new Write(0, 2, null, null, "값", WAS))).done()).isEmpty();
    }

    @Test
    void 비어_있지_않거나_없는_자리에는_쓰지_않는다() throws Exception {
        Path form = sample();
        var got = HwpxFiller.fill(form, List.of(
                new Write(0, 1, null, null, "덮어쓰기"), new Write(0, 0, null, null, "표를 담은 문단"), new Write(0, 99, null, null, "없는 문단"),
                new Write(3, 0, null, null, "없는 구역"), new Write(0, 3, 0, 5, "덮어쓰기"), new Write(0, 3, 5, 99, "줄 밖"), new Write(0, 2, null, null, " \n ")));
        assertThat(got.done()).isEmpty();
        assertThat(read(got.file()).get("Contents/section0.xml").replace("&#128512;", "😀")).isEqualTo(SECTION);
    }

    @Test
    void 이상한_파일은_오류로_알린다() throws Exception {
        Path bad = folder.resolve("1.hwpx");
        var write = List.of(new Write(0, 0, null, null, "값"));
        Files.writeString(bad, "zip이 아님");
        assertThatThrownBy(() -> HwpxFiller.fill(bad, write)).isInstanceOf(IOException.class);
        zip(bad, "<!DOCTYPE a [<!ENTITY x SYSTEM \"file:///c:/windows/win.ini\">]><a>&x;</a>"); // 바깥 파일을 읽으려는 XML
        assertThatThrownBy(() -> HwpxFiller.fill(bad, write)).isInstanceOf(IOException.class);
        zip(bad, " ".repeat(51 * 1024 * 1024)); // 압축을 풀면 너무 커지는 파일
        assertThatThrownBy(() -> HwpxFiller.fill(bad, write)).isInstanceOf(IOException.class);
    }
}
