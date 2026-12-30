package com.youth.backend.thread;

import kr.dogfoot.hwp2hwpx.Hwp2Hwpx;
import kr.dogfoot.hwplib.reader.HWPReader;
import kr.dogfoot.hwpxlib.writer.HWPXWriter;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.time.Duration;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.FutureTask;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;

/** 변환 담당: 1.hwp 옆에 1.hwpx를 만든다. 원본은 고치지 않는다 */
final class HwpConverter {
    private static final Logger log = LoggerFactory.getLogger(HwpConverter.class);
    private static final Duration LIMIT = Duration.ofSeconds(20); // 시험에서는 가장 긴 양식이 3초 안에 끝났다

    private HwpConverter() {
    }

    /** 만들었으면 true. 암호가 걸렸거나 깨진 파일은 false이고, 그 양식은 복사로만 쓴다 */
    static boolean convert(Path hwp) {
        // 사용자가 올린 파일이라 해석이 끝나지 않거나 메모리를 다 쓸 수 있다. 따로 돌려 업로드까지 멈추지 않게 한다
        var work = new FutureTask<Void>(() -> {
            write(hwp);
            return null;
        });
        // shortcut: 시간을 넘긴 작업은 끊지 못하고 뒤에 남는다. 이런 파일이 자주 오면 변환을 다른 프로세스로 옮긴다
        Thread.ofPlatform().daemon().name("hwp-convert").start(work);
        try {
            work.get(LIMIT.toMillis(), TimeUnit.MILLISECONDS);
            return true;
        } catch (ExecutionException e) {
            log.warn("HWP 변환 실패: {}", e.getCause().getClass().getSimpleName()); // 메시지에는 양식 내용이 섞일 수 있어 남기지 않는다
        } catch (TimeoutException e) {
            work.cancel(true);
            log.warn("HWP 변환 실패: 시간 초과");
        } catch (InterruptedException e) {
            work.cancel(true);
            Thread.currentThread().interrupt();
        }
        return false;
    }

    /** 다 만든 뒤에 이름을 바꾼다. 쓰다가 실패한 파일이 정상 파일처럼 남지 않는다 */
    private static void write(Path hwp) throws Exception {
        String name = hwp.getFileName().toString().replaceFirst("\\.hwp$", "");
        Path making = Files.createTempFile(hwp.toAbsolutePath().getParent(), name, ".part"); // 같은 파일을 동시에 바꿔도 섞이지 않는다
        try {
            HWPXWriter.toFilepath(Hwp2Hwpx.toHWPX(HWPReader.fromFile(hwp.toString())), making.toString());
            Files.move(making, hwp.resolveSibling(name + ".hwpx"), StandardCopyOption.REPLACE_EXISTING);
        } finally {
            Files.deleteIfExists(making);
        }
    }
}
