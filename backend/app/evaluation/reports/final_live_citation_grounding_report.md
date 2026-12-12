# Final Live Gemini Citation and Grounding Report

## Scope

Reviewed every live generated answer from the DOCX, TXT, multi-document, unsupported-question, and SSE cases. Source mappings below are from the actual API response/persisted conversation. The backend’s lexical audit is explicitly a proxy; it does not certify semantic entailment.

## Source mapping and support review

| Case / claim | Citation mapping | Passage review | Result |
|---|---|---|---|
| DOCX: checklist archive | S1 → `docx_policy.docx`, document `gUvrV_KjodLnIorc`, chunk `gUvrV_KjodLnIorc-936d7a05ff79e6fb` | Cited passage explicitly says “Orchid rehearsal checklist is stored in the Tern Archive.” | Supported by cited passage; lexical coverage 0.857. |
| DOCX: approval threshold | S1 → same DOCX document/chunk | Cited passage explicitly says “approval threshold is exactly three reviewers.” | Supported by cited passage; lexical coverage 0.714. |
| TXT: notice routing and checkpoint | S1 → `txt_policy.txt`, document `Nki7RR0if3Tsfk6e`, chunk `Nki7RR0if3Tsfk6e-e95976d97d349508` | Cited passage states Cedar desk and 14:30 UTC. | Supported by cited passage; lexical coverage 0.833. |
| Multi-doc: Team Blue window | S1 → `team_blue.txt`, document `XuVeo6hnOnfB3dnN`, chunk `XuVeo6hnOnfB3dnN-d4fa7e7531cc0ede` | Passage states Thursday at 15:00 UTC. | Supported by cited passage; lexical coverage 0.818. |
| Multi-doc: Team Red window | S2 → `team_red.txt`, document `0RUIGvQ1QKJCnF-c`, chunk `0RUIGvQ1QKJCnF-c-116c3b6cb14fbdc2` | Passage states Monday at 10:00 UTC. | Supported by cited passage; lexical coverage 0.818. |
| Multi-doc: shared archive | S1 and S2 → respective Blue and Red chunks above | Both passages state Atlas-Sim release notes are archived in the Cobalt Ledger. | Supported by both cited passages; lexical coverage 0.643. |
| Unsupported: Juniper budget amount | S1 → `txt_policy.txt`, document `Nki7RR0if3Tsfk6e`, chunk `Nki7RR0if3Tsfk6e-e95976d97d349508` | Passage discusses Juniper routing and review time, not a budget. | Gemini abstained and supplied no amount. Citation mapping is valid, but the passage cannot prove a corpus-wide absence; treat the negative claim as weakly supported, not semantically entailed. |
| SSE: approval threshold | S1 → `docx_policy.docx`, document `gUvrV_KjodLnIorc`, chunk `gUvrV_KjodLnIorc-936d7a05ff79e6fb` | Passage explicitly says three reviewers. | Supported by cited passage; lexical coverage 0.875. |

All emitted citation IDs mapped to the returned source IDs, document IDs, and chunk IDs. No invalid source IDs were observed. No page references were present for these DOCX/TXT fixtures.

## Unsupported-question answer

**Question:** What exact budget amount in dollars is allocated to the Juniper support team?

**Answer:** “The information regarding the exact budget amount in dollars allocated to the Juniper support team was not found in the uploaded documents [S1].”

No amount was fabricated. The automated phrase detector initially marked this case false because it did not recognize “was not found in the uploaded documents”; manual review confirms explicit abstention. The cited TXT passage is relevant context but cannot establish absence from every possible document, so the negative statement’s entailment remains limited.

## Uncited and weak claims

- DOCX and multi-document answers contain uncited introductory/section-heading text; these phrases are framing rather than factual claims.
- The unsupported answer’s claim of nonexistence is inherently stronger than a single retrieved passage can establish. The no-invention behavior passed, but this does not prove the absence of that budget in every corpus location.
- Lexical coverage is not semantic entailment and is not presented as such. Independent human semantic review was not performed.

