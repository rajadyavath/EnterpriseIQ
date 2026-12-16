# Evaluation protocol

Run the real retrieval benchmark with no model; use `--include-llm` only
with cached Gemma served by local Ollama. Run on an ingested synthetic database.

```powershell
& .\.venv\Scripts\python.exe -m evaluation.run
& .\.venv\Scripts\python.exe -m evaluation.run --include-llm
```

SQL uses independently written reference queries against current database
contents, with result-row equality and explicit order checks where requested.
Unsupported questions must abstain; a blocked query or an unavailable model
is not counted as a correct abstention. The retrieval score checks top-source
identity for three annotated policy queries and abstention on one out-of-domain
query. These small regression sets are not broad accuracy estimates. They
don't assess multi-turn conversations, production data, unsupported intents
in general, or whether excerpt wording completely answers a question.
Per-case elapsed time includes workflow and execution. A median cannot
be compared to a warm/cold benchmark unless the setup is stated.
