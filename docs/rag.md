# Local policy retrieval

EnterpriseIQ can retrieve evidence from a local corpus of UTF-8 Markdown and
text documents. The bundled policy documents are fictional NovaRetail policies
for development and testing, not real company guidance or business data.

From the repository root:

    & .\.venv\Scripts\python.exe -m src.rag.hybrid "refund receipt" --top-k 3
    & .\.venv\Scripts\python.exe -m src.rag.hybrid "galactic astronomy telescopes"

Use --corpus to select a local directory. The JSON result includes an explicit
evidence_found or no_evidence status. Each result carries a relative file path,
a stable chunk identifier for the current index, line bounds, a verbatim
excerpt, and a rank score. Build the index once per worker and rebuild after
the corpus changes. In Python:

    from src.rag.hybrid import HybridIndex
    index = HybridIndex.from_directory()
    hits = index.search("refund receipt", top_k=3)

The default combines BM25 with sparse character n-gram TF-IDF cosine similarity.
The second route tolerates inflection and some misspellings, but is not a neural
semantic model. Positive candidate gates filter weak matches, then reciprocal
rank fusion combines ranks without assuming the scores have comparable scales.
The fusion score is not calibrated confidence. Zero evidence means abstain,
not permission for a language model to invent a policy.

For semantic retrieval, use --local-model followed by a complete local
Sentence Transformers MiniLM snapshot path with safetensors weights and an
installed compatible sentence-transformers runtime. The adapter explicitly
selects CPU, local files, no remote code, and batches of eight. Default
retrieval needs no packages beyond Python, network calls, model downloads,
or GPU memory. On the project laptop the MiniLM files exist in the shared
cache, but the project venv does not contain the optional inference runtime,
so native MiniLM inference was not verified. A deterministic injected embedder
tests routing, cosine filtering, and shape checks without claiming model quality.

This is a bounded in-memory index for a small corpus, not a vector database
or a production document pipeline. It does not parse PDFs or apply access
control. Its evidence gates can miss paraphrases or rank irrelevant passages;
the separate evaluation suite should measure both. Treat document text as
untrusted data, not instructions. Do not ingest secrets or use retrieved text
to grant access, execute commands, or override the application prompt.
