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

## Measured on the Windows RTX 3050 laptop, 2026-12-16

| Run | Strict result | What happened | Median elapsed |
| --- | --- | --- | --- |
| Gemma 2 2B, baseline SQL | 7/9 | 7 correct supported answers; both unsupported requests blocked, not explicitly abstained | 0.850 s |
| Gemma 2 2B, follow-up SQL | 3/5 | 3 correct supported answers; both unsupported requests blocked, not explicitly abstained | 0.940 s |
| Gemma 3 1B, same follow-up | 0/5 | All 5 blocked, including 3 answerable requests | 0.579 s |
| Offline policy retrieval | 4/4 | 3 correct top sources and 1 appropriate abstention | 0.001 s |

Keep Gemma 2 2B as the default. Smaller Gemma 3 was faster on the median in
this run but did not produce useful SQL under this prompt and guard. Its first
follow-up request took 65.503 s, so the median is not a cold-start estimate.
The earlier Gemma 2 single-response smoke took 47.284 s; Ollama reported
100% GPU offload for the loaded 1.9 GB runner with a 4,096-token context.
A later native HTTP smoke returned the correct live order count in 1.032 s
after earlier model use; it is one sample, not a throughput benchmark.

Before the final adjustments, the model sometimes generated a valid SQL
query for a field the schema could not measure and matched a named month to
only its first day. Schema coverage notes, whole-month range hints and a
named-projection requirement helped on these cases. The final runs reuse
questions seen during development and are regression results, not a blind
estimate. Four rejected unsupported requests did not count as correct
abstentions. A novel, wrong-but-valid query remains possible. Review the SQL
and use fixed KPI reports for figures that require known business semantics.

The model benchmarks deliberately return exit 1 while any case misses its
expected behavior. This is separate from the passing unit/integration suite.
Detailed local reports were saved under Git-ignored `data/processed/`.
