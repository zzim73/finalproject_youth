"""스레드 화면 시험. 가짜 Spring 응답으로 thread.js를 실제 브라우저에서 움직여 본다. 서버, DB, OpenAI를 쓰지 않는다

Chromium이 없으면 건너뛴다. 설치: .venv\\Scripts\\python -m playwright install chromium
"""
import json
import mimetypes
import unittest
from pathlib import Path

from playwright.sync_api import Error, sync_playwright

SCREEN, SPRING = Path(__file__).parent.parent / "frontend" / "ai", "http://localhost:8080/"
FORMS = "신청서", "견적서"


def field(no: int, label: str, form="신청서", section=None, common=None, by="USER"):
    return dict(fieldId=f"f{no}", form=form, section=section, label=label, kind="기본정보", common=common, fillBy=by, maxLength=None,
                lengthGuide=None, guide=None, when="항상", condition=None, notes=[])


FIELDS = [field(1, "성명", common="성명"), field(2, "주소", common="주소"), field(3, "업체명"), field(4, "업체명", "견적서"),
          field(5, "금액"), field(6, "금액", "견적서", "임대차 계약"), field(7, "직위"), field(8, "분야")]


class ScreenTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.play = sync_playwright().start()
        cls.addClassCleanup(cls.play.stop)
        try:
            cls.browser = cls.play.chromium.launch()
        except Error as e:
            raise unittest.SkipTest("Chromium이 없음") from e
        cls.addClassCleanup(cls.browser.close)

    def open(self, common: dict | None, profile: dict | None = None, values: dict | None = None, status="OPEN"):
        """common이 None이면 아직 저장한 적 없는 문서"""
        notice = dict(title="공고", purpose=None, applyStart=None, applyEnd=None, applyMethods=[], docsStart=None, docsEnd=None)
        form = dict(notice=notice, applicantTypes=[], documents=[], forms=[dict(name=n, who=None, types=[]) for n in FORMS],
                    fields=FIELDS, criteria=[], skipped=[], files=["신청서.hwpx"])
        answers = None if common is None else dict(applicantType=None, common=common, values=values or {}, questions=[], asked=False)
        detail = dict(threadId=1, itemId="x", threadType="POLICY", title="시험", status=status, createdAt="2026-01-01T00:00:00Z",
                      updatedAt="2026-01-01T00:00:00Z", form=form, answers=answers, profile=profile or {}, drafts=[], chat=None)
        self.saved = []

        def reply(route):
            url, method = route.request.url.split("?")[0], route.request.method
            file = SCREEN / url.removeprefix(SPRING)
            if url == SPRING + "api/threads/1/answers" and method == "PUT":
                self.saved.append(json.loads(route.request.post_data))
                route.fulfill(json=dict(updatedAt="2026-01-01T00:00:01Z", answers=self.saved[-1] | dict(questions=[], asked=False)))
            elif url == SPRING + "api/threads/1":
                route.fulfill(json=detail)
            elif url == SPRING + "api/threads/1/files":
                route.fulfill(json=dict(status=status, files=[], left=[], retry=False))
            elif url.startswith(SPRING) and file.is_file():
                route.fulfill(body=file.read_bytes(), content_type=mimetypes.guess_type(file.name)[0] or "text/plain")
            else:  # 글꼴처럼 바깥에서 받는 것
                route.abort()

        page = self.browser.new_page()
        self.addCleanup(page.close)
        page.set_default_timeout(5000)
        page.route("**/*", reply)
        page.goto(SPRING + "thread.html#1")
        page.wait_for_selector(".steps")
        return page

    def test_빈_칸만_보기에서_적는_동안_칸이_사라지지_않는다(self):
        page = self.open({"성명": "김가상", "주소": "가상로 1"}, values={"f7": "대표"})
        page.click(".filterBtn")
        box = page.locator(".formCard label.value", has_text="업체명")
        self.assertFalse(page.locator(".formCard label.value", has_text="직위").is_visible())  # 채운 칸은 감춘다
        box.locator("input").click()
        page.keyboard.type("가상상사")
        self.assertTrue(box.is_visible())
        self.assertEqual(box.locator("input").input_value(), "가상상사")
        page.click(".filterBtn")
        page.click(".filterBtn")
        self.assertFalse(box.is_visible())  # 다시 누르면 그때 거른다

    def test_항목이_다른_칸은_묶지_않는다(self):
        page = self.open({"성명": "김가상", "주소": "가상로 1"})
        self.assertEqual(page.locator(".formCard label.value", has_text="금액").count(), 2)
        same = page.locator(".formCard label.value", has_text="업체명")
        self.assertEqual(same.count(), 1)  # 항목까지 같으면 한 번만 적는다
        same.locator("input").fill("가상상사")
        page.locator(".formCard label.value", has_text="금액").first.locator("input").fill("100")
        page.click(".saveState button")
        page.wait_for_function("document.querySelector('.saveState').dataset.state === 'saved'")
        self.assertEqual(self.saved[-1]["values"], {"f3": "가상상사", "f4": "가상상사", "f5": "100"})

    def test_한쪽에만_적힌_칸은_다_적은_것처럼_보이지_않는다(self):
        page = self.open({"성명": "김가상", "주소": "가상로 1"}, values={"f3": "가상상사"})
        boxes = page.locator(".formCard label.value", has_text="업체명").locator("input")
        self.assertEqual([boxes.nth(i).input_value() for i in range(boxes.count())], ["가상상사", ""])

    def test_저장한_문서에_새로_채운_값도_다음으로_갈_때_저장한다(self):
        page = self.open({"성명": "김가상"}, {"성명": "다른이름", "주소": "가상로 1"})
        self.assertEqual(page.locator(".saveState").get_attribute("data-state"), "save")
        page.click(".responses button >> nth=0")
        page.wait_for_function("document.querySelector('.steps [aria-current]').textContent === '마무리'")
        self.assertEqual([s["common"] for s in self.saved], [{"성명": "김가상", "주소": "가상로 1"}])

    def test_새로_채운_값이_없으면_저장하지_않는다(self):
        page = self.open({"성명": "김가상", "주소": ""}, {"주소": "가상로 1"})  # 지운 값은 다시 채우지 않는다
        self.assertEqual(page.locator(".saveState").get_attribute("data-state"), "saved")
        page.click(".responses button >> nth=0")
        page.wait_for_function("document.querySelector('.steps [aria-current]').textContent === '마무리'")
        self.assertEqual(self.saved, [])

    def test_처음_여는_문서는_미리_채운_값을_저장한다(self):
        page = self.open(None, {"성명": "김가상", "이메일": "a@example.com"})
        page.click(".responses button >> nth=0")
        page.wait_for_function("document.querySelector('.steps [aria-current]').textContent === '내 정보'")
        self.assertEqual([s["common"] for s in self.saved], [{"성명": "김가상"}])  # 양식에 없는 이메일은 보내지 않는다

    def test_승인한_문서에는_새로_채우지_않는다(self):
        page = self.open({"성명": "김가상"}, {"주소": "다른 문서의 주소"}, status="DONE")
        self.assertEqual(page.locator(".saveState").get_attribute("data-state"), "done")
        self.assertNotIn("다른 문서의 주소", page.inner_text("#thread"))


if __name__ == "__main__":
    unittest.main()
