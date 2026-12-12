# DocuSense AI - Day 4 Conflicting Evidence Report

The disposable corpus contains:

- Report A: 92.5% accuracy
- Report B: 88.0% accuracy

The live conflict case retrieved both documents and returned citation-validated source mapping.

The prompt now explicitly directs Gemini to:

- identify both documents
- present both values
- cite each value from its own source
- state that the documents conflict
- avoid choosing one value as correct
- correct a misleading premise only when evidence contradicts it

This report does not prove the live model followed every instruction in every run. Independent human review of the conflict answer remains required.
