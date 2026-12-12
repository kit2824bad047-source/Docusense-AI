# DocuSense AI - Day 4 Retrieval Quality Report

The synthetic Day 4 dataset contains 10 cases: 8 answerable and 2 insufficient/unanswerable.

## Metrics

- Answerable-case denominator: 8
- Retrieval success: 8/8
- Synthetic retrieval success rate: 100%
- MRR: 0.875
- Insufficient/unanswerable denominator: 2

These metrics describe only disposable synthetic evidence and must not be presented as real-world accuracy.

## Measured latency

- Semantic median: 3.5907 ms; P95: 4.1691 ms
- BM25 median: 1.1130 ms; P95: 1.9069 ms
- Hybrid median: 5.9761 ms; P95: 6.8076 ms

The benchmark did not measure context assembly separately. It did not evaluate Gemini first-token latency directly.
