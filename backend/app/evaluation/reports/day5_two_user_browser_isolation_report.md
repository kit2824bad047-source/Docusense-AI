# Day 5 Two-User Browser Isolation Report

## Setup

Created two disposable authenticated users against the isolated backend. Owner A uploaded two synthetic TXT documents; Owner B uploaded one. The two browser pages used different local origins and therefore separate origin-scoped local storage. All three documents were processed and indexed only in temporary test storage.

## Results

| Check | Result | Observation |
|---|---|---|
| Owner A document library | PASS | Listed Owner A's two files only. |
| Owner B document library | PASS | Listed Owner B's one file only. |
| Owner A scope selector | PASS | Offered all authorized documents and Owner A's two indexed files only. |
| Owner A all-document retrieval | PASS | Two citations mapped to Owner A source metadata; no Owner B source appeared. |
| Owner A query naming Owner B's file | PASS | Returned a not-found response and only Owner A source cards; no Owner B text, filename, or citation was returned. |
| Owner A selected-document retrieval | PASS | Returned one citation associated with the selected Owner A document. |
| Owner B positive control | PASS | Returned one citation associated with Owner B's own document. |
| Conversation history isolation | PASS | Before Owner B asked a question, Owner B's history was empty while Owner A had a saved conversation. |
| Logout protection | PASS | Owner B logout led to login; a direct `/workspace` navigation redirected to login. |
| Independent browser contexts | NOT TESTED | The browser pages used different origins, not independent Playwright browser contexts. |
| Foreign-ID metadata/delete probes from browser | NOT TESTED | Not repeated manually in the browser; backend ownership tests were included in the full suite. |

## Conclusion

The two-user browser checks found no cross-user documents, source cards, citations, or conversation history. The positive control confirmed that Owner B could retrieve Owner B's own source. This is evidence from disposable test data, not a production-corpus audit. Backend authorization coverage also ran in the 74-test regression suite.

No private source excerpts or synthetic marker values are included in this report.
