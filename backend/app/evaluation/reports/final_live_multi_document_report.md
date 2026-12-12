# Final Live Gemini Multi-Document Validation

## Setup

- Fixtures: `team_red.txt` and `team_blue.txt`, indexed with the DOCX/TXT fixtures in the isolated disposable collection.
- Model: `gemini-3.5-flash-lite` through the existing Gemini integration.
- Result: PASS; HTTP 200; elapsed time: **2,918.80 ms**.

## Question and answer

**Question sent:** Compare Team Red and Team Blue?s simulated maintenance windows, and state where both teams archive Atlas-Sim release notes.

The apostrophe in the intended question was converted to `?` by the Windows console input encoding; this records the exact question received by the API.

**Expected:** Team Red: Monday at 10:00 UTC. Team Blue: Thursday at 15:00 UTC. Both archive Atlas-Sim release notes in the Cobalt Ledger.

**Gemini answer:**

> Based on the retrieved documents:
>
> * **Simulated Maintenance Windows:**
>   * **Team Blue** (`team_blue.txt`): Its simulated maintenance window is Thursday at 15:00 UTC [S1].
>   * **Team Red** (`team_red.txt`): Its simulated maintenance window is Monday at 10:00 UTC [S2].
>
> * **Atlas-Sim Release Notes Archive:**
>   * Both teams archive their Atlas-Sim release notes in the **Cobalt Ledger** (`team_blue.txt` [S1] and `team_red.txt` [S2]).

## Citation evidence

| Source ID | Document ID | Filename | Chunk ID | Supported facts |
|---|---|---|---|---|
| S1 | `XuVeo6hnOnfB3dnN` | `team_blue.txt` | `XuVeo6hnOnfB3dnN-d4fa7e7531cc0ede` | Thursday, 15:00 UTC, Cobalt Ledger |
| S2 | `0RUIGvQ1QKJCnF-c` | `team_red.txt` | `0RUIGvQ1QKJCnF-c-116c3b6cb14fbdc2` | Monday, 10:00 UTC, Cobalt Ledger |

Both source IDs mapped to the correct document and chunk. All five expected facts appeared in cited passages. The application returned `validated_source_mapping`; factual claim lexical coverage was 0.818 for each maintenance-window claim and 0.643 for the combined archive claim. Uncited section headings and introductory framing were non-factual. Lexical overlap is not semantic entailment.

