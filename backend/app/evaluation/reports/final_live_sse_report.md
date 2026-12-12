# Final Live Gemini SSE Validation

## Live stream

- Question: What is the exact approval threshold for the Orchid rehearsal checklist?
- Model: `gemini-3.5-flash-lite`
- Result: PASS; elapsed time **2,463.98 ms**.
- Event sequence: `meta` → `token` → `token` → `done`.
- `meta` supplied the disposable conversation ID and DOCX source metadata.
- Two provisional token events were received; citations were not considered verified until completion.
- No `error` event was emitted.

**Token text:** “The exact approval threshold for the Orchid rehearsal checklist is three reviewers .”

**Final `done` answer:** “The exact approval threshold for the Orchid rehearsal checklist is three reviewers [S1].”

**Final citation:** S1 → `docx_policy.docx`, document `gUvrV_KjodLnIorc`, chunk `gUvrV_KjodLnIorc-936d7a05ff79e6fb`; source mapping validated.

## Error handling and disconnect

- The focused chat/SSE regression suite passed **9 tests**. Its `test_upstream_failure_has_no_success_answer_and_keeps_user_only_turn` case verifies an injected provider failure emits an error rather than a success-shaped answer. This is regression evidence, not a live Gemini failure.
- Live SSE completed without provider error or timeout.
- Client-disconnect cancellation was not tested against a live provider stream.

## Conversation persistence

- API re-authentication and GET after streaming reopened the conversation with two messages (`user`, `assistant`); the final SSE answer was present.
- Browser check: refreshed `/chat`, opened the sidebar, selected the disposable conversation, and verified the question, answer, and `[S1]` citation were restored.

