"""양식 파일에서 글자 꺼내기 (AI를 쓰지 않는다). 표는 [칸 줄,칸] 표시를 남겨 두고 view()로 줄 단위로 모은다"""
import io
import re
import struct
import zipfile
import zlib

import olefile
import pdfplumber
from lxml import etree

MAX_UNPACKED = 50_000_000  # 압축을 풀었을 때 크기. 작은 파일이 풀리면서 커져 서버를 멈추게 하지 못하게


class FormError(Exception):
    """사용자에게 그대로 보여 줘도 되는 안내"""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def _unreadable(message: str) -> FormError:
    return FormError("UNSUPPORTED_FILE", message)


LOCKED = "암호가 걸린 파일이에요. 암호를 풀고 다시 올려 주세요."
TOO_BIG = "파일 내용이 너무 커요."


def _hwp(data: bytes) -> str:
    with olefile.OleFileIO(io.BytesIO(data)) as ole:
        flags = struct.unpack("<I", ole.openstream("FileHeader").read()[36:40])[0]
        if flags & 2:
            raise _unreadable(LOCKED)
        if flags & 4:
            raise _unreadable("배포용 한글 파일은 읽을 수 없어요. 다른 형식의 파일을 올려 주세요.")
        names = sorted((e for e in ole.listdir() if e[0] == "BodyText"), key=lambda e: int(e[1][7:]))
        out, total = [], 0
        for name in names:
            d = ole.openstream(name).read()
            if flags & 1:
                z = zlib.decompressobj(-15)
                d = z.decompress(d, MAX_UNPACKED)
                if z.unconsumed_tail:
                    raise _unreadable(TOO_BIG)
            total += len(d)
            if total > MAX_UNPACKED:
                raise _unreadable(TOO_BIG)
            _hwp_section(d, out)
    return "\n".join(out)


def _hwp_section(d: bytes, out: list[str]) -> None:
    i = 0
    while i + 4 <= len(d):
        head = struct.unpack_from("<I", d, i)[0]
        i += 4
        tag, size = head & 1023, head >> 20
        if size == 4095:  # 길이가 커서 뒤에 따로 적힌 경우
            size = struct.unpack_from("<I", d, i)[0]
            i += 4
        b = d[i:i + size]
        i += size
        if tag == 72 and len(b) >= 34:  # 표의 칸
            col, row = struct.unpack_from("<HH", b, 8)
            if row < 1000 and col < 200:  # 머리말·글상자는 주소가 엉뚱한 값
                out.append(f"[칸 {row},{col}]")
        elif tag == 67:  # 문단 글자
            t, j = "", 0
            while j + 2 <= len(b):
                c = struct.unpack_from("<H", b, j)[0]
                if c >= 32:
                    t += b[j:j + 2].decode("utf-16le", "ignore")
                    j += 2
                elif c in (0, 10, 13) or c >= 24:
                    t += "\n" if c == 10 else " " if c >= 24 else ""
                    j += 2
                else:  # 그림·표 자리 등은 16바이트
                    t += "\t" if c == 9 else ""
                    j += 16
            if t.strip():
                out.append(t.strip())


def _hwpx(data: bytes) -> str:
    out = []
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        sections = [i for i in z.infolist() if re.search(r"section\d+\.xml$", i.filename)]
        if not sections:
            raise _unreadable("한글 파일의 내용을 찾지 못했어요.")
        if sum(i.file_size for i in sections) > MAX_UNPACKED:
            raise _unreadable(TOO_BIG)
        parser = etree.XMLParser(resolve_entities=False, no_network=True)
        for info in sorted(sections, key=lambda i: int(re.findall(r"(\d+)\.xml", i.filename)[0])):
            for e in etree.fromstring(z.read(info), parser).iter():
                if not isinstance(e.tag, str):
                    continue
                tag = etree.QName(e).localname
                if tag == "tc":
                    a = e.find("{*}cellAddr")
                    out.append(f"\n[칸 {a.get('rowAddr')},{a.get('colAddr')}]\n" if a is not None else "\n[칸]\n")
                elif tag == "p":
                    out.append("\n")
                elif tag == "t":
                    out.append("".join(e.itertext()))
    return re.sub(r"\n\s*\n+", "\n", "".join(out)).strip()


def _pdf(data: bytes) -> str:
    out = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for n, page in enumerate(pdf.pages, 1):
            out.append(f"[{n}쪽]\n" + (page.extract_text() or ""))
            for table in page.extract_tables():  # 표는 칸 구분이 사라지지 않게 한 번 더 적는다
                rows = [" | ".join((c or "").replace("\n", " ") for c in r) for r in table]
                out.append("[표]\n" + "\n".join(rows))
    return "\n".join(out)


READERS = {"hwp": _hwp, "hwpx": _hwpx, "pdf": _pdf}


def read(name: str, data: bytes) -> str:
    """파일 하나 → 글자. 못 읽으면 FormError"""
    kind = name.rsplit(".", 1)[1].lower() if "." in name else ""
    if kind not in READERS:
        raise _unreadable("HWP, HWPX, PDF 파일만 읽을 수 있어요.")
    if kind == "hwp" and data[:2] == b"PK":  # 확장자만 hwp인 hwpx
        kind = "hwpx"
    try:
        text = READERS[kind](data)
    except FormError:
        raise
    except Exception as e:  # 깨진 파일은 라이브러리마다 다른 오류를 낸다
        raise _unreadable("파일을 읽지 못했어요. 파일이 깨지지 않았는지 확인해 주세요.") from e
    if len(re.sub(r"\[[^\]]*\]|\s", "", text)) < 50:
        raise _unreadable("글자가 거의 없어요. 스캔한 파일이면 글자가 있는 파일로 올려 주세요.")
    return text


def _cell(s: str) -> str:
    """칸 안의 줄바꿈은 " / "로 남긴다. "기업소개⏎페이지"처럼 짧은 제목이 두 줄이면 AI가 뒷줄을 빼거나 두 칸으로 나눠서 이어 붙인다"""
    lines = [x.strip() for x in s.strip().split("\n") if x.strip()]
    title = len(lines) == 2 and len("".join(lines)) <= 20 and re.fullmatch(r"[가-힣A-Za-z\s]+", lines[0]) and re.fullmatch(r"[가-힣A-Za-z\s]+|\([가-힣A-Za-z\s]+\)", lines[1])
    return (" " if title else " / ").join(lines)


def view(text: str) -> str:
    """표의 칸들을 한 줄로 모은다: '# 성명 | 홍길동 | 생년월일'. LLM에 넣는 모양이자 원문 대조용"""
    out, last = "", None
    for part in re.split(r"(\[칸 \d+,\d+\])", text):
        m = re.fullmatch(r"\[칸 (\d+),(\d+)\]", part)
        if m:
            out += " | " if m[1] == last and m[2] != "0" else "\n# "
            last = m[1]
        elif last is not None and len(part) < 1500:
            out += _cell(part)
        else:
            out += part.strip()
    return re.sub(r"[ \t]+", " ", out)
