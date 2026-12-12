# DocuSense AI - Day 4 Performance Report

## Retrieval

- Semantic: median 3.5907 ms, P95 4.1691 ms
- BM25: median 1.1130 ms, P95 1.9069 ms
- Hybrid: median 5.9761 ms, P95 6.8076 ms

## Live Gemini and SSE

- Live calls: 10
- Total measured request/SSE completion median: approximately 1198.4 ms
- Total measured request/SSE completion P95: approximately 3387.9 ms

The P95 is sample-based and the 10-call sample should not be treated as production capacity data.

## Not instrumented

- Gemini first-token latency
- Context assembly latency
- Browser/network TLS latency

These remain follow-up measurements for a dedicated benchmark with streaming timing instrumentation.
