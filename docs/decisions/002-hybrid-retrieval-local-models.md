# ADR 002: Hybrid retrieval with local models and ChromaDB

- Status: accepted
- Date: 2026-12-10

## Context

Questions about stocks mix meaning ("how has it done lately?") with exact terms (tickers,
dates, figures). Claude has no embeddings endpoint, so we choose our own. The demo should
run for free, offline after one model download, and be easy for a reviewer to inspect.

## Decision

- **Embeddings:** `BAAI/bge-small-en-v1.5` through fastembed (ONNX, no PyTorch). Free, local.
- **Store:** ChromaDB on disk with cosine distance. We pass our own vectors so Chroma never
  downloads a model. The index records the embedding model name and refuses to open with a
  different one.
- **Keyword search:** BM25 over the same chunks, because vectors blur tickers and numbers.
- **Fusion:** reciprocal rank fusion (k = 60). It needs no score calibration between the two
  searches.
- **Rerank:** local cross-encoder `Xenova/ms-marco-MiniLM-L-6-v2` on the top 30, keep 6.
- **Numbers computed in code, not by the model:** 52-week range, averages and returns are
  written into snapshot chunks. Claude quotes and compares them.
- **Citations:** Claude `search_result` blocks, one per retrieved chunk.
- **Eval:** labels are chunk-id prefixes; recall@k and MRR need no LLM.

## Consequences

- The first `index` or `eval-rag` run downloads about 70 MB (embeddings) and about 80 MB
  (reranker), roughly 150 MB in total. Later runs are offline. A larger reranker
  (`BAAI/bge-reranker-base`, about 1 GB) is a one-line config change if quality needs it.
- BM25 is rebuilt in memory from the stored chunks; fine for a few hundred chunks, not for
  millions.
- yfinance is unofficial and can change. Sources sit behind `MarketDataSource`, and tests use
  synthetic data, so CI never depends on it.
- Filings and long documents are not ingested yet. `split_text` is ready for them.
