"""data/clean/*.parquet → DuckDB(data/youth.duckdb) 적재 + 출처별 생김새·분포·이상값 리포트(data/reports/*.html)
ydata-profiling이 Python 3.14를 아직 지원하지 않아 같은 역할만 가볍게 직접 만든다.

사용: .venv/bin/python analysis/profile_report.py
"""
import html, re
from pathlib import Path
import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
CLEAN, REPORTS, DB = ROOT / "data" / "clean", ROOT / "data" / "reports", ROOT / "data" / "youth.duckdb"
DATE = re.compile(r"^(\d{4})[-.]?(\d{2})[-.]?(\d{2})")
# 검토용: 개인 휴대폰·이메일이 들어 있는 칸 (기관 대표번호 02-, 1588- 등은 세지 않음)
CONTACT = {"휴대폰": r"(?<!\d)01[016789][-.\s)]?\d{3,4}[-.\s]?\d{4}(?!\d)", "이메일": r"[\w.+-]+@[\w-]+\.[\w.-]+"}


def as_number(s):
    n = pd.to_numeric(s, errors="coerce")
    return n if n.notna().mean() > 0.8 else None  # 80% 이상 숫자로 읽히면 숫자 칸으로 본다


def as_date(s):
    t = s.dropna().astype(str)
    if t.empty or t.str.match(DATE).mean() < 0.8 or t.str.fullmatch(r"\d{9,}").mean() > 0.8:
        return None  # 정책번호처럼 날짜로 시작하는 긴 번호는 날짜로 보지 않는다
    e = t.str.extract(DATE).dropna()
    d = pd.to_datetime(e[0] + "-" + e[1] + "-" + e[2], errors="coerce")
    return d if d.notna().any() else None


def profile_col(s):
    """칸 하나의 요약과 이상 신호."""
    n = len(s)
    blank = s.isna() | s.astype(str).str.strip().isin(["", "nan", "None", "-", "0"])
    info = {"결측·빈값": f"{blank.mean():.0%}", "고유값": s.nunique()}
    flags = []
    if blank.mean() > 0.5:
        flags.append("절반 이상 비어 있음")
    if s.nunique() == 1:
        flags.append("값이 하나뿐")
    num, dates = as_number(s), as_date(s)
    if dates is not None:
        d = dates.dropna()
        info["분포"] = f"{d.min():%Y-%m-%d} ~ {d.max():%Y-%m-%d}"
        if (d > pd.Timestamp("2030-01-01")).any() or (d < pd.Timestamp("2000-01-01")).any():
            flags.append(f"날짜 이상값 {int(((d > pd.Timestamp('2030-01-01')) | (d < pd.Timestamp('2000-01-01'))).sum())}건")
    elif num is not None:
        q1, q3 = num.quantile([.25, .75])
        out = ((num < q1 - 3 * (q3 - q1)) | (num > q3 + 3 * (q3 - q1))).sum()
        info["분포"] = f"최소 {num.min():g} · 중앙 {num.median():g} · 최대 {num.max():g}"
        if out:
            flags.append(f"극단값 {out}건")
    else:
        top = s.astype(str).value_counts().head(5)
        info["분포"] = " · ".join(f"{html.escape(k[:25])} ({v})" for k, v in top.items())
        if s.astype(str).str.len().max() > 3000:
            flags.append("아주 긴 글 있음")
    info["이상 신호"] = ", ".join(flags)
    return info


def contacts(df):
    """연락처 종류별로 (들어 있는 행 수, 칸별 건수)."""
    out = {}
    for kind, pat in CONTACT.items():
        hit = pd.DataFrame({c: df[c].astype(str).str.contains(pat, regex=True, na=False) for c in df.columns})
        out[kind] = (int(hit.any(axis=1).sum()), {c: int(n) for c, n in hit.sum().items() if n})
    return out


def report(name, df, found):
    review = "".join(f"<li>{k}: {n:,}행 — " + ", ".join(f"{html.escape(c)} {m}" for c, m in cols.items()) + "</li>"
                     for k, (n, cols) in found.items() if n) or "<li>없음</li>"
    rows = "".join(
        f"<tr><td>{html.escape(c)}</td>" + "".join(f"<td>{v}</td>" for v in profile_col(df[c]).values()) + "</tr>"
        for c in df.columns)
    sample = df.head(5).map(lambda v: html.escape(str(v)[:80])).to_html(escape=False, index=False)
    return f"""<!doctype html><meta charset="utf-8"><title>{name}</title>
<style>body{{font-family:system-ui;margin:24px}}table{{border-collapse:collapse;font-size:13px}}
td,th{{border:1px solid #ddd;padding:4px 8px;vertical-align:top}}td:last-child{{color:#c0392b}}</style>
<p><a href="index.html">← 전체 목록</a></p><h1>{name}</h1><p>{len(df):,}건 · 칸 {df.shape[1]}개</p>
<h2>검토 필요: 개인 연락처가 들어 있는 행</h2><ul>{review}</ul>
<h2>칸별 생김새</h2><table><tr><th>칸</th><th>결측·빈값</th><th>고유값</th><th>분포</th><th>이상 신호</th></tr>{rows}</table>
<h2>예시 5건</h2>{sample}"""


def main():
    REPORTS.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(DB))
    index = []
    for f in sorted(CLEAN.glob("*.parquet")):
        df = pd.read_parquet(f)
        con.execute(f'CREATE OR REPLACE TABLE "{f.stem}" AS SELECT * FROM read_parquet(?)', [str(f)])
        found = contacts(df)
        (REPORTS / f"{f.stem}.html").write_text(report(f.stem, df, found), encoding="utf-8")
        flag = " · ".join(f"{k} {n:,}행" for k, (n, _) in found.items() if n)
        index.append(f'<li><a href="{f.stem}.html">{f.stem}</a> — {len(df):,}건, 칸 {df.shape[1]}개'
                     + (f' <b style="color:#c0392b">[검토: {flag}]</b>' if flag else "") + "</li>")
        print(f"{f.stem:24s} 리포트·테이블 생성")
    (REPORTS / "index.html").write_text(
        '<!doctype html><meta charset="utf-8"><title>데이터 프로파일</title>'
        f'<h1>출처별 데이터 프로파일</h1><ul>{"".join(index)}</ul>', encoding="utf-8")
    con.close()


if __name__ == "__main__":
    main()
