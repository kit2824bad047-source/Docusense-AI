# Day 5 Browser Test Report

## Environment and scope

Manual browser testing used the Vite frontend on two local origins, each authenticated as a different disposable user, and an isolated FastAPI backend with temporary uploads and ChromaDB storage. Test documents were synthetic TXT files. Production uploads and the production collection were not used for browser experiments.

## Results

| Workflow | Result | Evidence |
|---|---|---|
| Unauthenticated access to `/workspace` | PASS | Redirected to login. |
| Incorrect login | PASS | Rejected with the generic incorrect-email-or-password message; no account-existence disclosure observed. |
| Registration and password visibility | PASS | Two disposable accounts registered; visibility toggle operated. |
| Multiple-file upload | PASS | Owner A uploaded two files in one request. |
| Duplicate upload | PASS after fix | Initial 409 rendered a generic Axios message. Nested error normalization was fixed; retry rendered a filename-specific duplicate message. |
| Document processing indicators | PASS after fix | Extraction, chunk, embedding, and index actions updated the library status; three disposable TXT documents reached Ready to chat. |
| All-document question and citations | PASS | Live answer displayed two source cards mapped to the two Owner A documents and their retrieved chunks. |
| Selected-document question | PASS | Live answer displayed one source card from the selected Owner A document. |
| Cross-user question from Owner A | PASS | Asking about Owner B's document did not return Owner B content or metadata; the response indicated the information was not found and the displayed sources belonged to Owner A. |
| Owner B positive control | PASS | Owner B received a citation to Owner B's own document. |
| Conversation history isolation | PASS | Owner B's history was empty before Owner B's first question while Owner A had a separate saved conversation. |
| Conversation deletion | PASS | Confirmation was shown; accepting deleted the disposable conversation and left the history empty. |
| Logout and protected route | PASS | Owner B was redirected to login after logout; a subsequent `/workspace` navigation remained at login. |
| Theme toggle | PASS | Light and dark theme controls changed and were restored. |
| Chat/Workspace responsive layout | PASS after fix | Checked at 1440x900, 768x1024, and 390x844; no page-level horizontal overflow remained. |

## Live generation and citation evidence

Four live Gemini requests completed in the browser and rendered as completed assistant messages through the existing SSE client. The tested requests covered a two-document comparison, an Owner A query naming Owner B's document, a selected-document question, and an Owner B question about Owner B's own file. Citation cards retained retrieved source IDs, filenames, chunk IDs, and the absence of page metadata for TXT sources. No retrieved excerpts, test markers, or API credentials are reproduced here.

## Issues found and resolved

1. A duplicate-upload 409 initially displayed `Request failed with status code 409`. The response detail was nested by the multi-upload endpoint. Error normalization now handles the nested message and filename; the browser retry passed.
2. The first cold embedding request exceeded the shared 10-second client timeout. The backend completed the isolated embedding afterward. Embedding and indexing requests now use a 120-second per-request timeout; subsequent embedding operations completed and the UI reported the current status.
3. Initial Chat navigation raised `ReferenceError: Cannot access 'selectedDocument' before initialization`. The derived value was moved before the validating effect. Chat rendered and subsequent live requests completed.
4. The 768px navigation initially overflowed the page by 9 CSS pixels. The desktop-nav breakpoint was changed to `lg`; repeated viewport checks showed no page-level overflow.
5. Vite hot-module replacement briefly produced a context-boundary error while edited modules were being replaced. A full reload restored the development page. This was observed during live editing, not in the production build.

## Not performed

- Browser upload of PDF or DOCX files; those parsers are covered by the backend suite.
- Browser execution inside independent Playwright browser contexts. The two users were tested on separate local origins with separate origin storage.
- Direct browser requests using a foreign document ID or an attempted foreign-document deletion. Backend ownership tests ran in the full regression suite.
- Real-device, screen-reader, public-domain, TLS, or production reverse-proxy testing.

The initial 401, duplicate-upload 409, timeout, and Chat render error were observed during tests and are accounted for above; resolved issues are not represented as initially passing.
