package com.youth.backend.thread;

import kr.dogfoot.hwplib.object.HWPFile;
import kr.dogfoot.hwplib.tool.blankfilemaker.BlankFileMaker;
import kr.dogfoot.hwplib.writer.HWPWriter;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.zip.ZipFile;

import static org.assertj.core.api.Assertions.assertThat;

/** HWP → HWPX 변환. DB와 Python 없이 본다 */
class HwpConverterUnitTest {
    @TempDir Path folder;

    /** 글 한 줄이 든 진짜 HWP를 만든다 */
    static void sample(Path to) throws Exception {
        HWPFile hwp = BlankFileMaker.make();
        var p = hwp.getBodyText().getSectionList().get(0).getParagraph(0);
        if (p.getText() == null) p.createText();
        p.getText().addString("성명 김가상");
        HWPWriter.toFile(hwp, to.toString());
    }

    /** 글이 없는 HWP */
    static void blank(Path to) throws Exception {
        HWPWriter.toFile(BlankFileMaker.make(), to.toString());
    }

    @Test
    void HWP_옆에_글이_같은_HWPX를_만들고_원본은_그대로_둔다() throws Exception {
        Path hwp = folder.resolve("1.hwp");
        sample(hwp);
        byte[] before = Files.readAllBytes(hwp);

        assertThat(HwpConverter.convert(hwp)).isTrue();

        try (var zip = new ZipFile(folder.resolve("1.hwpx").toFile())) {
            String xml = new String(zip.getInputStream(zip.getEntry("Contents/section0.xml")).readAllBytes(), StandardCharsets.UTF_8);
            assertThat(xml).contains("성명 김가상");
        }
        assertThat(Files.readAllBytes(hwp)).isEqualTo(before);
        assertThat(names()).containsExactlyInAnyOrder("1.hwp", "1.hwpx");
    }

    @Test
    void 깨진_HWP는_실패로_알리고_만들다_만_파일을_남기지_않는다() throws Exception {
        Path broken = Files.writeString(folder.resolve("1.hwp"), "양식");
        assertThat(HwpConverter.convert(broken)).isFalse();

        sample(broken); // 앞은 정상이고 뒤가 잘린 파일
        byte[] all = Files.readAllBytes(broken);
        Files.write(broken, java.util.Arrays.copyOf(all, all.length / 2));
        assertThat(HwpConverter.convert(broken)).isFalse();

        assertThat(names()).containsExactlyInAnyOrder("1.hwp", "1.hwp.failed");
    }

    @Test
    void 실패한_HWP는_두_번째_hwpx_호출에서_재변환하지_않고_즉시_null을_준다() throws Exception {
        Path hwp = Files.writeString(folder.resolve("1.hwp"), "양식");
        assertThat(HwpConverter.hwpx(folder, 1)).isNull();
        assertThat(names()).containsExactlyInAnyOrder("1.hwp", "1.hwp.failed");

        sample(hwp); // 다시 변환한다면 이번에는 성공해서 1.hwpx가 생긴다
        assertThat(HwpConverter.hwpx(folder, 1)).isNull();
        assertThat(names()).containsExactlyInAnyOrder("1.hwp", "1.hwp.failed");
        assertThat(HwpConverter.pending(folder, 1)).isFalse();
    }

    @Test
    void 자리가_없어_못_바꾼_HWP는_실패로_표시하지_않고_다음에_바꾼다() throws Exception {
        sample(folder.resolve("1.hwp"));
        int all = HwpConverter.slots.drainPermits();
        try {
            assertThat(HwpConverter.hwpx(folder, 1)).isNull();
            assertThat(names()).containsExactly("1.hwp");
            assertThat(HwpConverter.pending(folder, 1)).isTrue();
        } finally {
            HwpConverter.slots.release(all);
        }
        assertThat(HwpConverter.hwpx(folder, 1)).isEqualTo(folder.resolve("1.hwpx"));
        assertThat(HwpConverter.pending(folder, 1)).isFalse();
    }

    java.util.List<String> names() throws Exception {
        try (var files = Files.list(folder)) {
            return files.map(f -> f.getFileName().toString()).toList();
        }
    }
}
