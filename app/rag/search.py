"""검색: 바깥에서는 search()만 부른다. 벡터는 팀 DB(chunk)에 있고, 켤 때 한 번 읽어 메모리에서 비교한다"""
import hashlib
import warnings
from collections import Counter, defaultdict
from datetime import date
from functools import lru_cache

import numpy as np
import pandas as pd
from sentence_transformers import SentenceTransformer

from .. import config
from .build_search_text import connect, load
from .schemas import Document, SearchHit, Source, SourceGroup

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


def is_past_policy(doc: Document, today: date) -> bool:
    """작년이나 그 전에 등록됐고 신청이 끝난 정책. 마감일이 없으면 끝났는지 날짜로 알 수 없어 넣지 않는다"""
    if doc.source is not Source.POLICY or doc.meta.apply_end is None:
        return False
    # 정책 번호는 등록일로 시작한다. 원본의 등록일(frstRegDt)과 836건 모두 연도가 같았다
    number = doc.item_ids[0].removeprefix(f"{Source.POLICY}:")
    try:
        registered = date.fromisoformat(number[:8])
    except ValueError:
        # 한 건 때문에 검색 전체가 멈추지 않게, 등록일을 모르는 정책은 지난 정책으로 보지 않는다
        warnings.warn(f"정책 번호에서 등록일을 읽지 못했어요: {number}")
        return False
    return registered.year < today.year and doc.meta.apply_end < today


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

    def search(self, query: str, groups: list[SourceGroup], today: date) -> list[SearchHit]:
        keyword = self.bm25.scores(query)
        meaning = self.vectors @ self.model.encode(query, normalize_embeddings=True)

        def rank(sources: list[Source]) -> list[int]:
            allowed = np.isin(self.sources, sources)
            # 겹치는 글자가 하나도 없는 문서는 키워드 순위를 줄 근거가 없어 뺀다
            return merge([top(keyword, allowed & (keyword > 0)), top(meaning, allowed)])

        by_group = [rank(GROUP_SOURCES[g]) for g in groups]
        past = {i for i, d in enumerate(self.docs) if is_past_policy(d, today)}
        overall = rank([s for g in groups for s in GROUP_SOURCES[g]] or list(Source))
        return [self.hit(self.docs[i]) for i in fill_seats(overall, by_group, past)]

    def hit(self, doc: Document) -> SearchHit:
        item = self.items.loc[doc.item_ids[0]]
        return SearchHit(
            doc_id=doc.doc_id, item_ids=doc.item_ids, title=item["title"],
            url=item["url"] if pd.notna(item["url"]) else None,
            text=doc.text, rounds=doc.meta.rounds,
        )


@lru_cache(maxsize=1)   # 모델과 문서는 실행할 때 한 번만 불러온다
def _index() -> SearchIndex:
    return SearchIndex()


def search(query: str, groups: list[SourceGroup], today: date) -> list[SearchHit]:
    """groups가 비어 있으면 전체에서 찾는다"""
    return _index().search(query, groups, today)
