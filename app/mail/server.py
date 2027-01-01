"""메일 보내기 MCP 서버. 도구는 send_mail 하나이고, 실제 배달은 Gmail이 한다.

부르는 쪽(remind.py, news.py)이 이 파일을 켜고, 다 쓰면 끈다. 따로 켜 둘 필요가 없다.
"""
import os
import smtplib
from email.message import EmailMessage
from html import escape
from typing import TypedDict

import psycopg
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError   # 이 오류의 글만 부른 쪽에 그대로 전해진다

from .. import config

FACE = config.ROOT / "frontend/ai/assets/mongddang.png"
EVERYONE = "회원"   # MAIL_TO가 이 말일 때만 진짜 회원에게 간다
mcp = MCPServer("youth-mail", log_level="CRITICAL")


class Card(TypedDict):
    label: str
    title: str
    due: str
    rows: dict[str, str]
    links: dict[str, str]


def test_to() -> str | None:
    """시험 메일을 받을 주소. None이면 진짜 회원에게 보낸다"""
    to = os.getenv("MAIL_TO", "").strip()
    if to != EVERYONE and "@" not in to:
        raise ToolError(f".env의 MAIL_TO에 시험 메일을 받을 주소를 적어 주세요. 진짜 회원에게 보낼 때만 '{EVERYONE}'이라고 적어요.")
    return None if to == EVERYONE else to


def member_email(user_id: int) -> str:
    with psycopg.connect(config.DATABASE_URL, connect_timeout=10) as db:
        row = db.execute("select email from users where user_id = %s and status = 'ACTIVE' and deleted_at is null", (user_id,)).fetchone()
    if not row:
        raise ToolError("메일을 받을 회원이 없어요.")
    return row[0]


def build(sender: str, to: str, subject: str, hello: str, intro: str, cards: list[Card], notes: list[str]) -> EmailMessage:
    """글자로만 된 메일과 카드 모양 메일을 같이 넣는다. 받는 쪽이 볼 수 있는 것을 고른다"""
    if not cards:
        raise ToolError("보낼 공고가 없어요.")
    if any(not url.startswith(("https://", "http://")) for c in cards for url in c["links"].values()):
        raise ToolError("링크는 http로 시작해야 해요.")
    mail = EmailMessage()
    mail["From"], mail["To"], mail["Subject"] = f"몽땅 비서 <{sender}>", to, subject
    text_cards = [
        line for c in cards
        for line in ("", c["label"], c["title"], c["due"], "",
                     *(f"{name}: {value}" for name, value in (*c["rows"].items(), *c["links"].items())))
    ]
    mail.set_content("\n".join([hello, "", intro, *text_cards, "", *notes]))

    def text(value: str) -> str:
        return escape(value).replace("\n", "<br>")

    # 메일 앱은 style 태그를 지우는 곳이 많아서 style 속성으로만 그린다
    colors = ["background:#4a66dc;color:#ffffff", "background:#ffffff;color:#4a66dc"]   # 첫 버튼만 진하게
    blocks = []
    for c in cards:
        table = "".join(f'<div style="margin-top:26px;font-size:13px;color:#8b8f9a">{escape(k)}</div><div style="font-size:15px;color:#222">{text(v)}</div>' for k, v in c["rows"].items())
        buttons = "".join(f'<a href="{escape(url)}" style="display:block;margin-top:14px;padding:15px;border:1px solid #cdd5f3;border-radius:26px;'
                          f'text-align:center;font-size:16px;font-weight:bold;text-decoration:none;{colors[i > 0]}">{escape(name)}</a>' for i, (name, url) in enumerate(c["links"].items()))
        blocks.append(f'''<div style="margin:36px 0;background:#f7f8fa;border:1px solid #e3e5ea;border-radius:12px;padding:30px 22px">
<div style="font-size:13px;color:#8b8f9a">{escape(c["label"])}</div>
<div style="font-size:19px;font-weight:bold;color:#111;line-height:1.4">{escape(c["title"])}</div>
<div style="margin-top:12px;font-size:15px;font-weight:bold;color:#d64545">{escape(c["due"])}</div>
{table}
</div>
{buttons}''')
    body = "\n".join(blocks)
    mail.add_alternative(f'''<div style="background:#f4f6fc;padding:56px 12px;font-family:'Apple SD Gothic Neo','Malgun Gothic',sans-serif;line-height:1.7;word-break:keep-all;overflow-wrap:anywhere">
<div style="max-width:500px;margin:0 auto;text-align:center">
<img src="cid:mongttang" width="76" height="78" alt="" style="border-radius:50%">
<p style="margin:18px 0 36px;font-size:20px;font-weight:bold;color:#222">{text(hello)}</p>
<div style="background:#ffffff;border-radius:18px;padding:44px 28px;text-align:left">
<div style="font-size:15px;color:#444">{text(intro)}</div>
{body}
</div></div>
<p style="max-width:500px;margin:32px auto 0;text-align:center;font-size:12px;color:#8b8f9a">{"<br>".join(map(escape, notes))}</p>
</div>''', subtype="html")
    mail.get_payload()[1].add_related(FACE.read_bytes(), "image", "png", cid="<mongttang>")
    return mail


@mcp.tool()
def send_mail(user_id: int, subject: str, hello: str, intro: str, cards: list[Card], notes: list[str]) -> str:
    """회원에게 공고 카드가 든 메일을 보낸다. 받는 주소는 고를 수 없고, 그 회원이 가입할 때 적은 이메일로만 간다.

    hello 맨 위 큰 글, intro 인사와 안내, cards 공고 카드 목록(label 지역 · 분야, title 공고 이름, due 빨간 마감 글, rows {항목: 내용}, links {버튼 이름: 주소}), notes 맨 아래 작은 글
    """
    sender, password = os.getenv("GMAIL_ADDRESS"), os.getenv("GMAIL_APP_PASSWORD")
    if not sender or not password:
        raise ToolError(".env에 GMAIL_ADDRESS와 GMAIL_APP_PASSWORD를 적어 주세요.")
    mail = build(sender, test_to() or member_email(user_id), subject, hello, intro, cards, notes)
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as gmail:
            gmail.login(sender, password.replace(" ", ""))   # 구글이 앱 비밀번호를 네 글자씩 띄워 보여 준다
            gmail.send_message(mail)
    except smtplib.SMTPAuthenticationError:
        raise ToolError("Gmail에 로그인하지 못했어요. GMAIL_ADDRESS와 GMAIL_APP_PASSWORD를 확인해 주세요.") from None
    except OSError as e:   # smtplib의 오류도 모두 여기에 든다
        raise ToolError(f"메일을 배달하지 못했어요 ({type(e).__name__}).") from None
    return "보냈어요."


if __name__ == "__main__":
    mcp.run()
