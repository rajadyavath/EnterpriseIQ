"""Local document retrieval: BM25 + cosine ranking with explicit evidence."""
from __future__ import annotations

import argparse
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path
import re

POLICY_DIR = Path(__file__).resolve().parents[2] / "docs" / "policies"
MAX_DOCUMENTS = 100
MAX_BYTES = 128_000
MAX_CHUNKS = 1_000
MAX_QUERY_CHARS = 2_000
_WORD = re.compile(r"[^\W_]+", re.UNICODE)
_STOP = frozenset(
    "a an and are as at be been but by can could did do does for from had has have "
    "how i if in into is it its may me my of on or our should so than that the their them "
    "then these they this those to too up us was we were what when where which who will "
    "with would you your please tell about".split()
)
Embedder = Callable[[Sequence[str]], Sequence[Sequence[float]]]


@dataclass(frozen=True)
class SearchHit:
    source: str
    chunk_id: str
    text: str
    score: float
    start_line: int
    end_line: int


@dataclass(frozen=True)
class _Chunk:
    source: str
    chunk_id: str
    text: str
    start_line: int
    end_line: int


def _terms(text: str) -> list[str]:
    return [word for word in _WORD.findall(text.casefold()) if word not in _STOP]


def _grams(terms: list[str]) -> Counter[str]:
    result: Counter[str] = Counter()
    for term in terms:
        padded = f"^{term}$"
        for width in (3, 4, 5):
            result.update(padded[i:i + width] for i in range(len(padded) - width + 1))
    return result


def _sparse_unit(
    counts: Counter[str], weights: dict[str, float]
) -> dict[str, float]:
    unseen_weight = max(weights.values(), default=1.0)
    values = {
        term: (1 + math.log(count)) * weights.get(term, unseen_weight)
        for term, count in counts.items()
    }
    norm = math.sqrt(sum(value * value for value in values.values()))
    return {key: value / norm for key, value in values.items()} if norm else {}


def _dense_unit(vector: Sequence[float]) -> tuple[float, ...]:
    values = tuple(float(value) for value in vector)
    if not values or not all(math.isfinite(value) for value in values):
        raise ValueError("Embedding values must be finite and nonempty")
    norm = math.hypot(*values)
    if not norm or not math.isfinite(norm):
        raise ValueError("Embedding norm must be finite and nonzero")
    return tuple(x / norm for x in values)


def _split(source: str, text: str, max_chars: int) -> list[_Chunk]:
    """Split at whitespace where possible, keeping offsets into the original text."""
    chunks = []
    start = 0
    line = 1
    while start < len(text):
        stop = min(len(text), start + max_chars)
        if stop < len(text):
            # Prefer a paragraph boundary without emitting tiny chunks;
            # preserve all non-whitespace even for very long tokens.
            minimum = start + max_chars // 2
            for separator in ("\n\n", "\n", " ", "\t"):
                boundary = text.rfind(separator, minimum, stop)
                if boundary != -1:
                    stop = min(stop, boundary + len(separator))
                    break
        region = text[start:stop]
        stripped = region.strip()
        if stripped:
            leading = region[:len(region) - len(region.lstrip())]
            first_line = line + leading.count("\n")
            chunks.append(_Chunk(source, f"{source}#chunk-{len(chunks) + 1}",
                                 stripped, first_line, first_line + stripped.count("\n")))
        line += region.count("\n")
        start = stop
    return chunks


def load_minilm_embedder(model_dir: Path) -> Embedder:
    """Opt in to CPU MiniLM from a local model folder, with no Hub fallback."""
    path = Path(model_dir).resolve(strict=True)
    if not path.is_dir() or not (path / "modules.json").is_file():
        raise ValueError("Provide a local Sentence Transformers model directory")
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError as error:
        raise RuntimeError("MiniLM needs the optional sentence-transformers runtime") from error

    model = SentenceTransformer(
        str(path), device="cpu", local_files_only=True, trust_remote_code=False,
        model_kwargs={"use_safetensors": True},
    )
    model.max_seq_length = 256

    def encode(texts: Sequence[str]) -> Sequence[Sequence[float]]:
        return model.encode(list(texts), batch_size=8, show_progress_bar=False).tolist()

    return encode


class HybridIndex:
    """Read-only in-memory index for a bounded local text/Markdown corpus."""

    def __init__(
        self, chunks: Sequence[_Chunk], *, embedder: Embedder | None = None,
        min_cosine: float | None = None,
    ):
        threshold = (0.40 if embedder else 0.30) if min_cosine is None else min_cosine
        if not 0 < threshold <= 1:
            raise ValueError("min_cosine must be greater than 0 and at most 1")
        self._chunks = tuple(chunks)
        self._embedder = embedder
        self._threshold = threshold
        self._term_counts = tuple(Counter(_terms(chunk.text)) for chunk in chunks)
        self._lengths = tuple(sum(counts.values()) for counts in self._term_counts)
        count = len(chunks)
        self._avg_len = (sum(self._lengths) / count if count else 0) or 1
        frequencies = Counter(term for counts in self._term_counts for term in counts)
        self._idf = {
            term: math.log1p((count - freq + 0.5) / (freq + 0.5))
            for term, freq in frequencies.items()
        }
        self._dense: tuple[tuple[float, ...], ...] = ()
        self._gram_idf: dict[str, float] = {}
        self._sparse: tuple[dict[str, float], ...] = ()
        if embedder and chunks:
            self._dense = self._encode([chunk.text for chunk in chunks])
        elif chunks:
            grams = [_grams(_terms(chunk.text)) for chunk in chunks]
            gram_frequency = Counter(gram for vector in grams for gram in vector)
            self._gram_idf = {
                term: 1.0 + math.log((count + 1) / (freq + 1))
                for term, freq in gram_frequency.items()
            }
            self._sparse = tuple(_sparse_unit(vector, self._gram_idf) for vector in grams)

    @classmethod
    def from_directory(
        cls, path: Path = POLICY_DIR, *, embedder: Embedder | None = None,
        min_cosine: float | None = None, max_chunk_chars: int = 1_000,
    ) -> HybridIndex:
        if not 80 <= max_chunk_chars <= 2_000:
            raise ValueError("max_chunk_chars must be between 80 and 2000")
        root = Path(path).resolve(strict=True)
        if not root.is_dir():
            raise ValueError("Corpus path must be a directory")
        candidates = []
        for entry in root.rglob("*"):
            if entry.suffix.lower() not in {".txt", ".md"} or entry.is_symlink():
                continue
            if not entry.resolve().is_relative_to(root) or not entry.is_file():
                continue
            candidates.append(entry)
            if len(candidates) > MAX_DOCUMENTS:
                raise ValueError(f"Corpus cannot exceed {MAX_DOCUMENTS} documents")
        chunks = []
        for entry in sorted(candidates, key=lambda item: item.relative_to(root).as_posix()):
            source = entry.relative_to(root).as_posix()
            with entry.open("rb") as fh:
                data = fh.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                raise ValueError(f"Document exceeds {MAX_BYTES} bytes: {source}")
            chunks.extend(_split(source, data.decode("utf-8-sig"), max_chunk_chars))
            if len(chunks) > MAX_CHUNKS:
                raise ValueError(f"Corpus cannot exceed {MAX_CHUNKS} chunks")
        return cls(chunks, embedder=embedder, min_cosine=min_cosine)

    def _encode(self, texts: Sequence[str]) -> tuple[tuple[float, ...], ...]:
        assert self._embedder is not None
        rows = tuple(_dense_unit(row) for row in self._embedder(texts))
        if len(rows) != len(texts) or len({len(row) for row in rows}) != 1:
            raise ValueError("Embedding dimensions or count are inconsistent")
        if self._dense and len(rows[0]) != len(self._dense[0]):
            raise ValueError("Query and document embedding dimensions do not match")
        return rows

    def search(self, query: str, top_k: int = 5) -> list[SearchHit]:
        if type(top_k) is not int or not 1 <= top_k <= 50:
            raise ValueError("top_k must be an integer between 1 and 50")
        if not isinstance(query, str) or len(query) > MAX_QUERY_CHARS:
            raise ValueError(f"query must be text with at most {MAX_QUERY_CHARS} characters")
        terms = _terms(query)
        if not terms or not self._chunks:
            return []
        unique = tuple(sorted(set(terms)))
        k1, b = 1.5, 0.75
        bm25 = []
        for lengths, counts in zip(self._lengths, self._term_counts):
            length_norm = k1 * (1 - b + b * lengths / self._avg_len)
            bm25.append(sum(
                self._idf[term] * counts[term] * (k1 + 1) / (counts[term] + length_norm)
                for term in unique if counts[term]
            ))
        if self._dense:
            vector = self._encode([query])[0]
            cosine = [math.fsum(x * y for x, y in zip(vector, row)) for row in self._dense]
        else:
            query_vector = _sparse_unit(_grams(terms), self._gram_idf)
            cosine = [
                math.fsum(weight * row.get(term, 0.0) for term, weight in query_vector.items())
                for row in self._sparse
            ]

        def order(indices: list[int], scores: list[float]) -> list[int]:
            return sorted(indices, key=lambda i: (-scores[i], self._chunks[i].chunk_id))

        lexical = order([i for i, score in enumerate(bm25) if score > 0], bm25)
        vector_rank = order([i for i, score in enumerate(cosine) if score >= self._threshold], cosine)
        # Do not allow a lone exact word to overrule poorly matching document evidence.
        # A one-term search can still find an exact subject/identifier.
        if len(unique) > 1:
            vector_matches = set(vector_rank)
            lexical = [
                i for i in lexical if sum(term in self._term_counts[i] for term in unique) >= 2
                or i in vector_matches
            ]
        fused: dict[int, float] = {}
        for ranking in (lexical, vector_rank):
            for rank, index in enumerate(ranking, 1):
                fused[index] = fused.get(index, 0.0) + 1.0 / (60 + rank)

        hits = []
        for i in sorted(fused, key=lambda i: (-fused[i], self._chunks[i].chunk_id))[:top_k]:
            chunk = self._chunks[i]
            hits.append(SearchHit(chunk.source, chunk.chunk_id, chunk.text, fused[i],
                                  chunk.start_line, chunk.end_line))
        return hits


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query")
    parser.add_argument("--corpus", type=Path, default=POLICY_DIR)
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--local-model", type=Path)
    args = parser.parse_args()
    try:
        embedder = load_minilm_embedder(args.local_model) if args.local_model else None
        index = HybridIndex.from_directory(args.corpus, embedder=embedder)
        hits = index.search(args.query, args.top_k)
    except (OSError, ValueError, RuntimeError) as error:
        parser.exit(1, f"Retrieval failed: {error}\n")
    print(json.dumps({
        "retrieval": "bm25+minilm" if embedder else "bm25+character-cosine",
        "status": "evidence_found" if hits else "no_evidence",
        "hits": [asdict(hit) for hit in hits],
    }, indent=2))


if __name__ == "__main__":
    main()
