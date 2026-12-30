"""검색: 바깥에서는 search()만 부른다. 벡터는 팀 DB(chunk)에 있고, 켤 때 한 번 읽어 메모리에서 비교한다"""
import hashlib
import re
from collections import Counter, defaultdict
from datetime import date, timedelta
from functools import lru_cache
from itertools import zip_longest
from urllib.parse import urlsplit

import numpy as np
import pandas as pd
from sentence_transformers import SentenceTransformer

from .. import config
from .build_search_text import connect, load
from .editions import asks_past, group_editions, newer_edition
from .schemas import Document, Message, Round, SearchHit, Source, SourceGroup
from .understand import refers_back

MODEL = "BAAI/bge-m3"
REVISION = "5617a9f61b028005a4858fdac845db406aefb181"
SAVE_SIZE = 256   # 벡터를 이만큼 만들 때마다 DB에 저장
BATCH_SIZE = 8   # 긴 문서가 한 묶음에 몰려도 메모리 16GB에서 버티도록 작게

BM25_K1 = 1.2
BM25_B = 0.75
GRAM_SIZE = 2
CANDIDATES = 100   # 키워드·벡터에서 각각 뽑는 수
RRF_K = 60
TOP_K = 10
MIN_SEATS = 3   # 고른 출처마다 보장하는 자리. 점수순으로만 채우면 한 출처가 상위 10개를 다 차지할 수 있다
ONE_YEAR = timedelta(days=365)
NAMED_RATIO = 0.8   # 과정 이름의 글자가 질문에 이만큼 들어 있으면 그 과정을 콕 집어 물은 것으로 본다
BRACKETS = re.compile(r"\([^)]*\)|\[[^\]]*\]")
NOT_LETTER = re.compile(r"[^0-9a-z가-힣]")
OPEN_POOL = 300   # 넓은 목록 질문에서 자격을 견줄 공고 수
EVENT_END = re.compile(r"^행사 기간: .*?(\d{4})년 (\d+)월 (\d+)일$", re.MULTILINE)
JOB_ALIO = "https://job.alio.go.kr/recruitview.do?idx="
YOUTH_CENTER = "https://www.youthcenter.go.kr/youthPolicy/ythPlcyTotalSearch/ythPlcyDetail/"
FRONT_PAGES = {"", "index.do", "main.do", "index.html"}
ALWAYS = "신청 기간: 상시 신청"
# "홈페이지 참고"나 "개인 신청 불가"만 적힌 공고가 많아, 서류 이름이 있을 때만 준비할 것이 있다고 본다
FORMS = re.compile(r"^제출 서류: .*?(?:신청서|지원서|원서|계획서|제안서|소개서|이력서|동의서|서약서|증명서|확인서|계약서|등본|초본|신분증|사본|생활기록부|명부)", re.MULTILINE | re.DOTALL)
MIN_NAME = 4   # 이보다 짧은 제목("브런치")은 답의 다른 말에 우연히 들어 있을 수 있다
MAX_PAST_POLICIES = 1   # 0으로 막지 않는 이유: 올해 공고가 아직 없으면 지난 공고가 유일한 단서일 수 있다

GROUP_SOURCES: dict[SourceGroup, list[Source]] = {
    SourceGroup.POLICY: [Source.POLICY],
    SourceGroup.RECRUIT: [Source.RECRUIT],
    SourceGroup.TRAINING: [Source.TRAINING],
    SourceGroup.CULTURE: [Source.CULTURE],
    SourceGroup.HOUSING: [Source.HOUSING_RENT, Source.HOUSING_SALE],
}


def grams(text: str) -> list[str]:
    joined = "".join(text.split()).lower()   # "lh 전세"로 물어도 문서의 "LH"를 찾게
    return [joined[i:i + GRAM_SIZE] for i in range(len(joined) - GRAM_SIZE + 1)]


class Bm25:
    def __init__(self, texts: list[str]) -> None:
        self.size = len(texts)
        self.postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
        lengths = np.zeros(self.size)
        for i, text in enumerate(texts):
            words = grams(text)
            lengths[i] = len(words)
            for gram, count in Counter(words).items():
                self.postings[gram].append((i, count))
        self.length_penalty = BM25_K1 * (1 - BM25_B + BM25_B * lengths / lengths.mean())

    def scores(self, query: str) -> np.ndarray:
        scores = np.zeros(self.size)
        for gram in grams(query):
            found = self.postings.get(gram)
            if not found:
                continue
            ids, counts = np.array(found).T
            idf = np.log(1 + (self.size - len(ids) + 0.5) / (len(ids) + 0.5))
            scores[ids] += idf * counts * (BM25_K1 + 1) / (counts + self.length_penalty[ids])
        return scores


def top(scores: np.ndarray, allowed: np.ndarray) -> list[int]:
    # stable: 점수가 같을 때도 순서가 매번 같아야 평가를 비교할 수 있다
    order = np.argsort(-scores, kind="stable")
    return order[allowed[order]][:CANDIDATES].tolist()


def merge(rankings: list[list[int]]) -> list[int]:
    scores: dict[int, float] = defaultdict(float)
    for ranking in rankings:
        for rank, i in enumerate(ranking, start=1):
            scores[i] += 1 / (RRF_K + rank)
    return sorted(scores, key=lambda i: (-scores[i], i))


def notice_url(source: Source, item_id: str, url: str | None) -> str | None:
    """공고 원문의 주소. 채용과 정책 데이터의 주소는 열에 넷이 기관 첫 화면이라 그 공고를 찾을 수 없다.
    채용은 모두 잡알리오에, 정책은 첫 화면일 때만 온통청년에 있는 그 공고로 보낸다"""
    number = item_id.partition(":")[2]
    if source is Source.RECRUIT:
        return JOB_ALIO + number
    link = urlsplit(url or "")
    if source is Source.POLICY and link.path.strip("/") in FRONT_PAGES and not link.query and not link.fragment:
        return YOUTH_CENTER + number
    return url


def is_past_policy(doc: Document, today: date) -> bool:
    """신청이 끝난 지 1년이 넘은 정책. 작년에 끝난 것을 모두 막지 않는 이유: 새해 첫날에 지난해 정책이 한꺼번에 빠진다"""
    # 마감일이 없으면 언제 끝났는지 알 수 없어 넣지 않는다. "신청 마감"으로만 적힌 글은 대부분 연도도 적혀 있지 않다
    end = doc.meta.apply_end
    return doc.source is Source.POLICY and end is not None and end < today - ONE_YEAR


def open_rounds(doc: Document, today: date) -> list[Round]:
    """아직 시작하지 않은 회차. 모집 마감일은 데이터에 없어 시작일로 본다. 오늘 시작하는 회차는 아직 모집하는 곳이 있어 남긴다"""
    return [r for r in doc.meta.rounds if r.start >= today]


def is_open(doc: Document, today: date) -> bool:
    """지금 신청하거나 볼 수 있는가. "신청 마감"으로만 적혀 날짜가 없는 정책은 받는 중인지 알 수 없어 넣지 않는다"""
    if doc.source is Source.TRAINING:
        return bool(open_rounds(doc, today))
    if doc.source is Source.CULTURE:
        end = EVENT_END.search(doc.text)
        return bool(end) and date(*map(int, end.groups())) >= today
    return doc.meta.apply_end >= today if doc.meta.apply_end else ALWAYS in doc.text


def course_name(title: str) -> str:
    # "[AI융복합과정]"이나 "(Excel)"처럼 붙인 말은 물을 때 빼고 부르는 일이 많다
    return NOT_LETTER.sub("", BRACKETS.sub("", title.lower())) or NOT_LETTER.sub("", title.lower())


def is_named(name: str, query: str) -> bool:
    parts = set(grams(name))
    return bool(parts) and len(parts & set(grams(NOT_LETTER.sub("", query.lower())))) / len(parts) >= NAMED_RATIO


def fill_seats(overall: list[int], by_group: list[list[int]], past: set[int]) -> list[int]:
    """출처마다 MIN_SEATS자리를 먼저 주고, 남은 자리는 전체 점수순으로 채운다. 지난 정책(past)은 MAX_PAST_POLICIES개까지"""
    kept = [i for i in dict.fromkeys([*overall, *(i for r in by_group for i in r)]) if i in past][:MAX_PAST_POLICIES]
    # 자리를 나누기 전에 빼야 보장 자리의 빈칸도 같은 출처의 다음 순위로 채워진다
    dropped = past.difference(kept)
    overall = [i for i in overall if i not in dropped]
    by_group = [[i for i in r if i not in dropped] for r in by_group]
    # 보장 자리의 합이 TOP_K를 넘으면 아래 남은 자리 수가 음수가 되어 엉뚱한 문서가 들어온다
    reserved = list(dict.fromkeys(i for ranking in by_group for i in ranking[:MIN_SEATS]))[:TOP_K]
    rest = [i for i in overall if i not in reserved][:TOP_K - len(reserved)]
    place = {i: n for n, i in enumerate(overall)}
    # 보장 자리로만 들어온 문서는 전체 순위에 없을 수 있어 맨 뒤에 둔다
    return sorted(reserved + rest, key=lambda i: place.get(i, len(overall)))


def load_model() -> SentenceTransformer:
    try:
        return SentenceTransformer(MODEL, revision=REVISION)
    except (OSError, ValueError, RuntimeError) as e:
        raise RuntimeError(f"임베딩 모델 {MODEL}을 불러오지 못했어요: {e}") from e


def read_vectors(url: str | None) -> tuple[set[tuple[str, str]], dict[str, np.ndarray]]:
    """팀 DB chunk 표에서 지금 모델로 만든 것만: 저장된 (공고, 글 지문)과, 글 지문 → 벡터"""
    mine = "FROM chunk WHERE model = %s AND model_version = %s"
    with connect(url) as db:
        db.read_only = True
        saved = set(db.execute(f"SELECT item_id, text_hash {mine}", (MODEL, REVISION)).fetchall())
        # 같은 글은 벡터도 같아 한 번만 받는다. binary: 글자로 받으면 세 배쯤 크다. 앞 4바이트는 칸 수라서 뺀다
        rows = db.cursor(binary=True).execute(f"SELECT DISTINCT ON (text_hash) text_hash, embedding {mine}", (MODEL, REVISION))
        return saved, {key: np.frombuffer(v, ">f4", offset=4).astype(np.float32) for key, v in rows}


def save_vectors(url: str | None, rows: list[tuple[str, str, str, str, np.ndarray]]) -> None:
    """(공고, 문서 번호, 글, 글 지문, 벡터)를 저장한다. 공고마다 한 줄이라 그 공고의 예전 줄은 지운다"""
    with connect(url) as db:
        db.execute("LOCK TABLE chunk IN SHARE ROW EXCLUSIVE MODE")   # 두 서버가 같이 켜져도 같은 공고가 두 줄이 되지 않게
        db.execute("DELETE FROM chunk WHERE item_id = ANY(%s)", ([r[0] for r in rows],))
        with db.cursor().copy("COPY chunk (item_id, doc_id, content, text_hash, embedding, model, model_version) FROM STDIN") as copy:
            for *row, vector in rows:
                copy.write_row((*row, f"[{','.join(map(str, vector))}]", MODEL, REVISION))


def load_vectors(docs: list[Document], model: SentenceTransformer, url: str | None) -> np.ndarray:
    """팀 DB에 저장된 벡터를 쓰고, 처음 보는 글만 새로 만들어 DB에 넣는다"""
    # 글로 찾는다: DB의 공고가 몇 건 바뀌거나 순서가 달라져도 전부 다시 만들지 않게
    keys = [hashlib.sha256(d.text.encode()).hexdigest() for d in docs]
    saved, known = read_vectors(url)
    fresh = [(d, key) for d, key in zip(docs, keys) if key not in known or any((i, key) not in saved for i in d.item_ids)]
    if fresh:
        print(f"팀 DB에 없는 문서 {len(fresh)}건의 벡터를 넣어요.")
    # 나눠서 저장한다: 도중에 꺼져도 한 데까지는 남는다
    for n in range(0, len(fresh), SAVE_SIZE):
        part = fresh[n:n + SAVE_SIZE]
        new = {key: d.text for d, key in part if key not in known}
        if new:
            made = model.encode(list(new.values()), batch_size=BATCH_SIZE, normalize_embeddings=True, show_progress_bar=True)
            known.update(zip(new, made))
        save_vectors(url, [(i, d.doc_id, d.text, key, known[key]) for d, key in part for i in d.item_ids])
    return np.stack([known[key] for key in keys])


class SearchIndex:
    def __init__(self) -> None:
        self.docs, self.items = load(config.DATABASE_URL)
        self.sources = np.array([d.source for d in self.docs])
        texts = [d.text for d in self.docs]
        self.bm25 = Bm25(texts)
        self.model = load_model()
        self.vectors = load_vectors(self.docs, self.model, config.DATABASE_URL)
        self.editions = group_editions(self.docs)
        self.courses = {i: course_name(self.items.loc[d.item_ids[0], "title"]) for i, d in enumerate(self.docs) if d.meta.rounds}

    def mentioned(self, reply: str, today: date) -> list[SearchHit]:
        """답에서 제목을 말한 공고. 답에 나온 순서대로"""
        by_name: dict[str, list[int]] = defaultdict(list)
        for i, doc in enumerate(self.docs):
            by_name[NOT_LETTER.sub("", self.items.loc[doc.item_ids[0], "title"].lower())].append(i)
        text, keyword = NOT_LETTER.sub("", reply.lower()), self.bm25.scores(reply)
        found: dict[int, int] = {}
        # 긴 제목부터 찾아 지운다: "2026 취업날개 서비스 지원"만 말했는데 "취업날개 서비스 지원"까지 말한 것으로 보지 않게
        for name in sorted(by_name, key=len, reverse=True):
            if len(name) >= MIN_NAME and name in text:
                # 제목이 같은 과정이 여럿이면 지역과 기관까지 답과 가장 비슷한 것
                best = max(by_name[name], key=lambda i: (bool(open_rounds(self.docs[i], today)), keyword[i]))
                found[best] = text.index(name)
                text = text.replace(name, " " * len(name))
        newer = {i: newer_edition(i, self.docs, self.editions, today) for i in found}
        ids = dict.fromkeys(i if newer[i] is None else newer[i] for i in sorted(found, key=found.get))
        return [self.hit(self.docs[i], today, False) for i in ids][:TOP_K]

    def search(self, query: str, groups: list[SourceGroup], today: date) -> list[SearchHit]:
        keyword = self.bm25.scores(query)
        meaning = self.vectors @ self.model.encode(query, normalize_embeddings=True)

        still_open = {i for i in self.courses if open_rounds(self.docs[i], today)}
        open_names = {self.courses[i] for i in still_open}
        # 이미 시작한 과정은 이름으로 물었을 때만 하나 남겨 "없다"가 아니라 "이미 시작했다"고 답하게 한다
        named = [i for i, name in self.courses.items() if i not in still_open and name not in open_names and is_named(name, query)]
        hidden = self.courses.keys() - still_open - set(sorted(named, key=lambda i: -keyword[i])[:1])
        visible = np.ones(len(self.docs), dtype=bool)
        visible[list(hidden)] = False

        def rank(sources: list[Source]) -> list[int]:
            allowed = np.isin(self.sources, sources) & visible
            # 겹치는 글자가 하나도 없는 문서는 키워드 순위를 줄 근거가 없어 뺀다
            return merge([top(keyword, allowed & (keyword > 0)), top(meaning, allowed)])

        newer = {i: j for i in self.editions if (j := newer_edition(i, self.docs, self.editions, today)) is not None}
        compare = asks_past(query, today)

        def choose_edition(ranking: list[int]) -> list[int]:
            if compare:
                # 비교하려면 두 해가 다 있어야 한다. 관련 없는 정책의 지난 공고까지 자리를 차지하지 않게 맨 위만 짝을 붙인다
                paired = [[i, *self.editions.get(i, [])] for i in ranking[:MIN_SEATS]]
                return list(dict.fromkeys([i for pair in paired for i in pair] + ranking))
            return list(dict.fromkeys(newer.get(i, i) for i in ranking))

        by_group = [choose_edition(rank(GROUP_SOURCES[g])) for g in groups]
        past = set() if compare else {i for i, d in enumerate(self.docs) if is_past_policy(d, today)}
        overall = choose_edition(rank([s for g in groups for s in GROUP_SOURCES[g]] or list(Source)))
        return [self.hit(self.docs[i], today, i in newer) for i in fill_seats(overall, by_group, past)]

    def list_open(self, query: str, groups: list[SourceGroup], today: date) -> list[SearchHit]:
        """지금 신청할 수 있는 공고를 종류마다 고르게. 질문과 비슷한 것이 앞에 온다"""
        keyword = self.bm25.scores(query)
        meaning = self.vectors @ self.model.encode(query, normalize_embeddings=True)
        groups = groups or list(SourceGroup)
        found: list[list[SearchHit]] = []
        for group in groups:
            ids = [i for i, d in enumerate(self.docs) if d.source in GROUP_SOURCES[group] and is_open(d, today)
                   and newer_edition(i, self.docs, self.editions, today) is None]
            ranked = merge([sorted(ids, key=lambda i: -scores[i]) for scores in (keyword, meaning)])[:OPEN_POOL // len(groups)]
            found.append([self.hit(self.docs[i], today, False).model_copy(update={"open_total": len(ids)}) for i in ranked])
        return [h for row in zip_longest(*found) for h in row if h]

    def hit(self, doc: Document, today: date, has_newer: bool) -> SearchHit:
        rounds = open_rounds(doc, today) or doc.meta.rounds
        # 링크와 자격 판정도 남은 회차로 한다. 첫 회차의 링크를 열면 이미 끝난 모집이 나온다
        item_ids = [r.item_id for r in rounds] or doc.item_ids
        item, end = self.items.loc[item_ids[0]], doc.meta.apply_end
        return SearchHit(
            doc_id=doc.doc_id, source=doc.source, item_ids=item_ids, title=item["title"],
            url=notice_url(doc.source, item_ids[0], item["url"] if pd.notna(item["url"]) else None),
            text=doc.text, rounds=rounds, started=bool(rounds) and not open_rounds(doc, today),
            has_forms=doc.source is Source.POLICY and is_open(doc, today) and bool(FORMS.search(doc.text)),
            past_year=end.year if doc.source is Source.POLICY and end and end.year < today.year and not has_newer else None,
        )


@lru_cache(maxsize=1)   # 모델과 문서는 실행할 때 한 번만 불러온다
def _index() -> SearchIndex:
    return SearchIndex()


def search(query: str, groups: list[SourceGroup], today: date, wide: bool = False) -> list[SearchHit]:
    """groups가 비어 있으면 전체에서 찾는다. wide면 접수 중인 공고를 많이 돌려주고, 자격을 견준 뒤 shortlist가 줄인다"""
    index = _index()
    return index.list_open(query, groups, today) if wide else index.search(query, groups, today)


def documents() -> list[Document]:
    return _index().docs


def mentioned(question: str, history: list[Message], today: date) -> list[SearchHit]:
    """"이 공고들"처럼 앞 답의 공고를 가리켰으면 다시 찾지 않고 그 공고만. 작년과 견주는 질문은 지난 공고도 있어야 해서 새로 찾는다.
    비어 있으면(답이 이름을 줄여 말했을 때) 평소처럼 search로 찾는다"""
    if not refers_back(question, history) or asks_past(question, today):
        return []
    return _index().mentioned(history[-1].content, today)
