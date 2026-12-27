"""양식 파일(hwp, hwpx, docx, zip)에서 글 꺼내기. 못 읽는 파일이면 빈 글"""
import io
import re
import struct
import zipfile
import zlib
from xml.etree import ElementTree

MAX = 50_000_000   # 압축을 풀었을 때 허용하는 크기 (압축 폭탄 막기)


def read_file(data: bytes) -> str:
    # shortcut: pdf와 옛날 doc은 못 읽음, 필요하면 pdf 읽는 패키지를 추가
    try:
        if data[:4] == b"\xd0\xcf\x11\xe0":
            return _hwp(data)
        if data[:2] == b"PK":
            return _zip(data)
    except Exception:   # 남이 만든 파일이라 어디서든 깨질 수 있음. 깨진 파일은 "못 읽음"으로 다룬다
        pass
    return ""


def _zip(data: bytes, inner: bool = False) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        infos = z.infolist()
        if sum(i.file_size for i in infos) > MAX:
            return ""
        names = [i.filename for i in infos]
        if "word/document.xml" in names:
            return _paragraphs(z.read("word/document.xml"))
        sections = sorted((n for n in names if re.fullmatch(r"Contents/section\d+\.xml", n)),
                          key=lambda n: int(re.search(r"\d+", n)[0]))
        if sections:
            return "\n".join(_paragraphs(z.read(n)) for n in sections)
        if inner:
            return ""
        out = []
        for i in infos:   # 그냥 압축 파일이면 안에 든 양식을 하나씩
            if i.is_dir():
                continue
            name = i.filename
            if not i.flag_bits & 0x800:   # 옛날 방식으로 묶은 한글 이름
                try:
                    name = name.encode("cp437").decode("cp949")
                except UnicodeError:
                    pass
            body = z.read(i)
            try:
                text = _hwp(body) if body[:4] == b"\xd0\xcf\x11\xe0" else _zip(body, True) if body[:2] == b"PK" else ""
            except Exception:
                text = ""
            out.append(f"[파일: {name}]\n{text}")
        return "\n".join(out)


def _paragraphs(xml: bytes) -> str:
    """hwpx와 docx는 둘 다 문단(p) > 묶음(run, r) > 글(t) 모양"""
    out = []
    for p in ElementTree.fromstring(xml).iter():
        if p.tag.endswith("}p"):
            out.append("".join("".join(t.itertext()) for r in p if r.tag.endswith(("}run", "}r"))
                               for t in r if t.tag.endswith("}t")))
    return "\n".join(out)


def _ole(b: bytes) -> dict[str, bytes]:
    """hwp는 작은 파일들이 든 상자(OLE)"""
    ss, end = 1 << struct.unpack_from("<H", b, 30)[0], 0xFFFFFFF0
    dir0, _, cut, mini_fat0, _, difat0, _ = struct.unpack_from("<7I", b, 48)

    def sector(i):
        return b[(i + 1) * ss:(i + 2) * ss]

    def chain(i, table, get):
        out = []
        while i < end and len(out) <= len(table):
            out.append(get(i))
            i = table[i]
        return b"".join(out)

    difat, seen = list(struct.unpack_from("<109I", b, 76)), set()
    while difat0 < end and difat0 not in seen:
        seen.add(difat0)
        x = struct.unpack(f"<{ss // 4}I", sector(difat0))
        difat += x[:-1]
        difat0 = x[-1]
    fat = [n for i in difat if i < end for n in struct.unpack(f"<{ss // 4}I", sector(i))]
    directory = chain(dir0, fat, sector)
    mini_fat = chain(mini_fat0, fat, sector)
    mini_fat = struct.unpack(f"<{len(mini_fat) // 4}I", mini_fat)
    entries = []
    for o in range(0, len(directory), 128):
        n = struct.unpack_from("<H", directory, o + 64)[0]
        name = directory[o:o + max(0, n - 2)].decode("utf-16le", "ignore")
        entries.append((name, directory[o + 66], *struct.unpack_from("<II", directory, o + 116)))
    mini = chain(entries[0][2], fat, sector)
    return {name: (chain(start, mini_fat, lambda i: mini[i * 64:(i + 1) * 64]) if size < cut
                   else chain(start, fat, sector))[:size]
            for name, kind, start, size in entries if kind == 2}


def _hwp(b: bytes) -> str:
    f, out = _ole(b), []
    packed = f["FileHeader"][36] & 1
    for k in sorted((k for k in f if re.fullmatch(r"Section\d+", k)), key=lambda k: int(k[7:])):
        s, p = zlib.decompressobj(-15).decompress(f[k], MAX) if packed else f[k], 0
        while p + 4 <= len(s):
            h = struct.unpack_from("<I", s, p)[0]
            p += 4
            tag, size = h & 1023, h >> 20
            if size == 4095:
                size = struct.unpack_from("<I", s, p)[0]
                p += 4
            if tag == 67:   # 67 = 문단의 글
                words, i, text = struct.unpack_from(f"<{size // 2}H", s, p), 0, ""
                while i < len(words):
                    c = words[i]
                    if c >= 32:
                        text += chr(c)
                        i += 1
                    elif c in (0, 10, 13) or c >= 24:
                        text += " "
                        i += 1
                    else:   # 표·그림 표시는 8칸짜리
                        i += 8
                out.append(text.encode("utf-16", "surrogatepass").decode("utf-16", "ignore").strip())
            p += size
    return "\n".join(out)
