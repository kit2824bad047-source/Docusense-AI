# Final Live Gemini TXT Validation

## Setup

- Fixture: `txt_policy.txt`, uploaded and indexed in the isolated disposable account and Chroma directory.
- Model: `gemini-3.5-flash-lite` through the existing Gemini integration.
- Result: PASS; HTTP 200; elapsed time: **1,868.60 ms**.

## Question and answer

**Question:** Which desk routes priority-seven notices, and when is the next review checkpoint?

**Expected:** Priority-seven notices route to the Cedar desk; the next review checkpoint is 14:30 UTC.

**Gemini answer:**

> Based on the provided document, the Juniper support team routes priority-seven notices to the Cedar desk, and the next review checkpoint is at 14:30 UTC [S1].

## Citation evidence

| Source ID | Document ID | Filename | Chunk ID | Page refs |
|---|---|---|---|---|
| S1 | `Nki7RR0if3Tsfk6e` | `txt_policy.txt` | `Nki7RR0if3Tsfk6e-e95976d97d349508` | none |

The cited TXT passage states both the Cedar desk routing and the 14:30 UTC checkpoint. Both target facts were present in the cited passage. The application returned `validated_source_mapping`; the claim audit marked the answer `lexically_supported` (coverage 0.833). This lexical result is a proxy, not independent semantic entailment review.

