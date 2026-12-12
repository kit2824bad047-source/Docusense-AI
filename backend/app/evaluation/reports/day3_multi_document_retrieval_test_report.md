# DocuSense AI - Day 3 Multi-Document Retrieval Test Report

## Results

- Complete backend suite: 73 tests passed in 7.609 seconds.
- Day 3 focused suite: 5 tests passed.
- Frontend production build: passed.
- Docker Compose syntax was not re-run as a separate Day 3 change, but no Compose files changed.

## Disposable tests passed

- Multi-file TXT upload
- Duplicate byte-identical upload rejection
- Owner-only document listing
- Disposable PDF extraction and page count
- Disposable DOCX extraction
- TXT extraction and chunking
- Cross-document source assembly
- Selected/all retrieval path preservation
- Cross-user document metadata rejection
- Existing SSE and citation regression tests

## Retrieval behavior

- A selected `document_id` restricts semantic and BM25 retrieval to that document.
- No document ID searches authorized documents for the authenticated owner.
- Cross-document questions are document-diverse in RAG source assembly.
- Prompt context groups evidence by document filename.

All destructive and indexing experiments were run only in temporary directories. The production collection was not used for experiments.
