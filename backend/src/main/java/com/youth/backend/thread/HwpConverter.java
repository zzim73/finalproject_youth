package com.youth.backend.thread;

import kr.dogfoot.hwp2hwpx.Hwp2Hwpx;
import kr.dogfoot.hwplib.reader.HWPReader;
import kr.dogfoot.hwpxlib.writer.HWPXWriter;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.time.Duration;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.FutureTask;
import java.util.concurrent.Semaphore;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;

/** 변환 담당: 1.hwp 옆에 1.hwpx를 만든다. 원본은 고치지 않는다 */
final class HwpConverter {
    private static final Logger log = LoggerFactory.getLogger(HwpConverter.class);
    private static final Duration LIMIT = Duration.ofSeconds(20); // 시험에서는 가장 긴 양식이 3초 안에 끝났다
    private static final Duration WAIT = Duration.ofSeconds(5);   // 앞의 변환이 끝나 자리가 나기를 기다리는 시간
    // 한꺼번에 바꾸는 수. 시간을 넘긴 작업도 정말 끝날 때까지 자리를 차지해서 스레드가 끝없이 쌓이지 않는다
    static final Semaphore slots = new Semaphore(3);

    private HwpConverter() {
    }

    /** no번째 양식의 HWPX. 변환을 만들기 전에 올린 HWP는 지금 바꾼다. PDF거나 바꿀 수 없으면 null이고, 한 번 실패한 HWP는 다시 해 보지 않는다 */
    static Path hwpx(Path folder, int no) {
        Path hwpx = folder.resolve(no + ".hwpx"), hwp = folder.resolve(no + ".hwp");
        return Files.exists(hwpx) || Files.exists(hwp) && !Files.exists(failed(hwp)) && convert(hwp) ? hwpx : null;
    }

    /** 바꾸지도 실패하지도 않은 HWP가 남았으면 true. 자리가 없어 못 바꾼 것이라 나중에 다시 하면 된다 */
    static boolean pending(Path folder, int no) {
        Path hwp = folder.resolve(no + ".hwp");
        return Files.exists(hwp) && !Files.exists(folder.resolve(no + ".hwpx")) && !Files.exists(failed(hwp));
    }

    /** 실패 표시: 1.hwp.failed */
    private static Path failed(Path hwp) {
        return hwp.resolveSibling(hwp.getFileName() + ".failed");
    }

    /** 만들었으면 true. 암호가 걸렸거나 깨진 파일은 실패 표시를 남기고 false이며, 그 양식은 복사로만 쓴다 */
    static boolean convert(Path hwp) {
        try {
            if (!slots.tryAcquire(WAIT.toMillis(), TimeUnit.MILLISECONDS)) {
                log.warn("HWP 변환 미룸: 앞의 변환이 끝나지 않음"); // 파일 탓이 아니라서 실패로 표시하지 않는다
                return false;
            }
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            return false;
        }
        // 사용자가 올린 파일이라 해석이 끝나지 않거나 메모리를 다 쓸 수 있다. 따로 돌려 업로드까지 멈추지 않게 한다
        var work = new FutureTask<Void>(() -> {
            write(hwp);
            return null;
        });
        // shortcut: 시간을 넘긴 작업은 끊지 못하고 뒤에 남는다. 이런 파일이 자주 오면 변환을 다른 프로세스로 옮긴다
        Thread.ofPlatform().daemon().name("hwp-convert").start(() -> {
            try {
                work.run();
            } finally {
                slots.release();
            }
        });
        try {
            work.get(LIMIT.toMillis(), TimeUnit.MILLISECONDS);
            return true;
        } catch (ExecutionException e) {
            log.warn("HWP 변환 실패: {}", e.getCause().getClass().getSimpleName()); // 메시지에는 양식 내용이 섞일 수 있어 남기지 않는다
            markFailed(hwp);
        } catch (TimeoutException e) {
            work.cancel(true);
            log.warn("HWP 변환 실패: 시간 초과");
            markFailed(hwp);
        } catch (InterruptedException e) {
            work.cancel(true);
            Thread.currentThread().interrupt();
        }
        return false;
    }

    private static void markFailed(Path hwp) {
        try {
            Files.write(failed(hwp), new byte[0]);
        } catch (IOException e) { // 표시를 못 남기면 다음에 한 번 더 해 볼 뿐이다
            log.warn("HWP 변환 실패 표시를 남기지 못함: {}", e.getClass().getSimpleName());
        }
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
