import json
import subprocess
import sys
from pathlib import Path

import pytest

from src.rag.hybrid import HybridIndex, POLICY_DIR, load_minilm_embedder


def write_doc(path, content):
    path.write_bytes(content.encode("utf-8"))


def test_local_hybrid_ranking_and_provenance(tmp_path):
    nested = tmp_path / "warehouse"
    nested.mkdir()
    write_doc(nested / "inventory.md", "Inventory reserve\nReorder level alerts flag low stock.")
    write_doc(tmp_path / "returns.txt", "Refund approval records the customer and receipt.")
    write_doc(tmp_path / "excluded.json", '{"notes": "inventory reorder level"}')

    first, = HybridIndex.from_directory(tmp_path).search("inventory reorder level", top_k=1)
    assert first.source == "warehouse/inventory.md"
    assert first.chunk_id == "warehouse/inventory.md#chunk-1"
    assert (first.start_line, first.end_line) == (1, 2)
    assert first.text == "Inventory reserve\nReorder level alerts flag low stock."
    assert 0 < first.score < 1


def test_character_vector_tolerates_word_variants(tmp_path):
    write_doc(tmp_path / "stock.md", "Replenishing inventory")
    hit, = HybridIndex.from_directory(tmp_path).search("replenishment")
    assert hit.source == "stock.md"


def test_vector_without_keyword_overlap_and_threshold(tmp_path):
    write_doc(tmp_path / "a.md", "Freight late")
    write_doc(tmp_path / "b.md", "Payment settlement")

    def embed(texts):
        return [
            [1, 0] if text in {"Freight late", "delivery delayed"}
            else [-1, 0]
            for text in texts
        ]

    index = HybridIndex.from_directory(tmp_path, embedder=embed)
    hit, = index.search("delivery delayed")
    assert hit.source == "a.md"


def test_out_of_scope_or_empty_query_abstains(tmp_path):
    write_doc(tmp_path / "finance.md", "Paid invoices and refunds reconcile transaction balances.")
    index = HybridIndex.from_directory(tmp_path)
    for query in ("", "??!", "how is this", "galactic astronomy telescopes"):
        assert index.search(query) == []


def test_empty_corpus_never_calls_embedding(tmp_path):
    def unexpected(_):
        pytest.fail("Should not encode an empty corpus")
    assert HybridIndex.from_directory(tmp_path, embedder=unexpected).search("inventory") == []


def test_bounded_verbatim_chunks_are_stable(tmp_path):
    text = "\n\n".join(f"Receipt audit section {n} gives reconciliation evidence." for n in range(8))
    write_doc(tmp_path / "audit.md", text)
    idx = HybridIndex.from_directory(tmp_path, max_chunk_chars=90)
    hits = idx.search("receipt audit", top_k=50)
    assert len(hits) > 1
    assert all(len(hit.text) <= 90 and hit.text in text for hit in hits)
    assert all(1 <= hit.start_line <= hit.end_line <= text.count("\n") + 1 for hit in hits)
    assert hits == HybridIndex.from_directory(tmp_path, max_chunk_chars=90).search(
        "receipt audit", top_k=50
    )


def test_ties_are_stably_sorted_and_top_k_is_enforced(tmp_path):
    for file in ("z.md", "a.md", "k.md"):
        write_doc(tmp_path / file, "bookkeeping audit")
    assert [hit.source for hit in HybridIndex.from_directory(tmp_path).search(
        "bookkeeping audit", top_k=2
    )] == ["a.md", "k.md"]


@pytest.mark.parametrize("top_k", [0, -1, 51, True, 2.2])
def test_invalid_top_k_is_rejected(tmp_path, top_k):
    with pytest.raises(ValueError, match="top_k"):
        HybridIndex.from_directory(tmp_path).search("stock", top_k)


def test_bad_corpus_inputs_are_rejected(tmp_path):
    doc = tmp_path / "audit.md"
    write_doc(doc, "valid input")
    with pytest.raises(ValueError, match="directory"):
        HybridIndex.from_directory(doc)
    with pytest.raises(ValueError, match="max_chunk_chars"):
        HybridIndex.from_directory(tmp_path, max_chunk_chars=40)
    with pytest.raises(ValueError, match="min_cosine"):
        HybridIndex.from_directory(tmp_path, min_cosine=0)
    with pytest.raises(ValueError, match="query"):
        HybridIndex.from_directory(tmp_path).search("x" * 2001)
    write_doc(doc, "x" * 128_001)
    with pytest.raises(ValueError, match="Document exceeds"):
        HybridIndex.from_directory(tmp_path)


def test_malformed_embeddings_fail_closed(tmp_path):
    write_doc(tmp_path / "a.md", "Freight arrived")
    with pytest.raises(ValueError, match="finite"):
        HybridIndex.from_directory(tmp_path, embedder=lambda _: [[float("nan")]])
    with pytest.raises(ValueError, match="inconsistent"):
        HybridIndex.from_directory(tmp_path, embedder=lambda _: [[1], [2]])
    idx = HybridIndex.from_directory(
        tmp_path, embedder=lambda texts: [[1, 0]] if texts == ["Freight arrived"] else [[1]]
    )
    with pytest.raises(ValueError, match="do not match"):
        idx.search("shipment")


def test_local_model_path_gate(tmp_path):
    with pytest.raises(ValueError, match="local Sentence Transformers"):
        load_minilm_embedder(tmp_path)


def test_cli_uses_actual_policy_corpus():
    result = subprocess.run(
        [
            sys.executable, "-m", "src.rag.hybrid", "refund receipt",
            "--corpus", str(POLICY_DIR), "--top-k", "1",
        ],
        cwd=Path(__file__).resolve().parents[1], check=True, capture_output=True, text=True,
    )
    payload = json.loads(result.stdout)
    assert payload["retrieval"] == "bm25+character-cosine"
    assert payload["status"] == "evidence_found"
    assert payload["hits"][0]["source"] == "returns.md"
