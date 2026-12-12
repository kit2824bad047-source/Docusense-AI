# Final Live Gemini DOCX Validation

## Setup

- Fixture: `docx_policy.docx`, uploaded and indexed in the isolated disposable account and Chroma directory.
- Model: `gemini-3.5-flash-lite` through the existing Gemini integration.
- Result: PASS; HTTP 200; elapsed time: **9,543.61 ms**.

## Question and answer

**Question:** Where is the Orchid rehearsal checklist stored, and what is the exact approval threshold?

**Expected:** The checklist is stored in the Tern Archive; the approval threshold is three reviewers.

**Gemini answer:**

> Based on the provided document:
>
> * **Location of the Orchid rehearsal checklist:** It is stored in the Tern Archive [S1].
> * **Exact approval threshold:** It requires exactly three reviewers [S1].

## Citation evidence

| Source ID | Document ID | Filename | Chunk ID | Page refs |
|---|---|---|---|---|
| S1 | `gUvrV_KjodLnIorc` | `docx_policy.docx` | `gUvrV_KjodLnIorc-936d7a05ff79e6fb` | none |

The cited passage states that the checklist is stored in the Tern Archive and the approval threshold is exactly three reviewers. Both requested facts were present in the cited passage. The application returned `validated_source_mapping`; its claim audit marked both factual claims `lexically_supported` (coverage 0.857 and 0.714). The introductory phrase “Based on the provided document” was uncited and is non-factual framing.

Source-ID mapping is not a semantic-entailment guarantee; see the [citation grounding report](./final_live_citation_grounding_report.md).

