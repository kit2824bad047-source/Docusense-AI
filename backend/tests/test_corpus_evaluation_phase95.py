import json
import tempfile
import unittest
from pathlib import Path

from app.evaluation.run_live_validation import _safe_abstention, _source_integrity


class CorpusEvaluationPhase95Tests(unittest.TestCase):
    def test_explicit_live_abstention_requires_no_citations(self):
        answer = "The DOI assigned to this document was not found in the uploaded documents."

        self.assertTrue(_safe_abstention(answer, []))
        self.assertFalse(_safe_abstention(answer + " [S1]", [{"valid": True}]))

    def test_corpus_dataset_has_six_manually_referenced_question_types(self):
        dataset_path = (
            Path(__file__).parents[1]
            / "app"
            / "evaluation"
            / "dataset_corpus_v1.json"
        )
        dataset = json.loads(dataset_path.read_text(encoding="utf-8"))
        cases = dataset["cases"]
        question_types = {case["question_type"] for case in cases}

        self.assertGreaterEqual(len(cases), 6)
        self.assertTrue({
            "exact_fact_retrieval",
            "keyword_based_retrieval",
            "natural_language_question",
            "specific_detail_retrieval",
            "multi_chunk_reasoning",
            "unanswerable",
        }.issubset(question_types))
        for case in cases:
            if case["unanswerable"]:
                self.assertEqual(case["relevant_chunk_ids"], [])
            else:
                referenced_ids = {
                    item["chunk_id"] for item in case["source_references"]
                }
                self.assertTrue(set(case["relevant_chunk_ids"]).issubset(referenced_ids))

    def test_source_integrity_checks_chunk_document_filename_and_pages(self):
        class FakeCollection:
            def get(self, ids, include):
                metadata = {
                    "chunk-a": {
                        "document_id": "doc-a",
                        "filename": "A.pdf",
                        "page_refs": "[]",
                    },
                }
                found_ids = [chunk_id for chunk_id in ids if chunk_id in metadata]
                return {
                    "ids": found_ids,
                    "metadatas": [metadata[chunk_id] for chunk_id in found_ids],
                }

        class FakeChroma:
            def __init__(self, upload_dir, collection):
                self.chroma_dir = Path(temporary_directory) / "chroma"
                self.upload_dir = upload_dir
                self.collection = collection

            def get_client_and_collection(self, path):
                return None, self.collection

        with tempfile.TemporaryDirectory() as temporary_directory:
            upload_dir = Path(temporary_directory) / "uploads"
            metadata_dir = upload_dir / "metadata"
            metadata_dir.mkdir(parents=True)
            (metadata_dir / "doc-a.json").write_text(
                json.dumps({"id": "doc-a", "name": "A.pdf"}),
                encoding="utf-8",
            )
            (metadata_dir / "doc-b.json").write_text(
                json.dumps({"id": "doc-b", "name": "B.pdf"}),
                encoding="utf-8",
            )
            chroma = FakeChroma(upload_dir, FakeCollection())
            sources = [
                {
                    "source_id": "S1",
                    "chunk_id": "chunk-a",
                    "document_id": "doc-a",
                    "filename": "A.pdf",
                    "page_references": [],
                },
                {
                    "source_id": "S2",
                    "chunk_id": "chunk-a",
                    "document_id": "doc-b",
                    "filename": "B.pdf",
                    "page_references": [7],
                },
                {
                    "source_id": "S3",
                    "chunk_id": "missing-chunk",
                    "document_id": "doc-a",
                    "filename": "A.pdf",
                    "page_references": [],
                },
            ]
            checks = _source_integrity(chroma, sources)

        self.assertEqual(checks[0]["chunk_exists"], True)
        self.assertEqual(checks[0]["document_id_matches"], True)
        self.assertEqual(checks[0]["filename_matches_document_metadata"], True)
        self.assertEqual(checks[0]["page_references_match_vector_metadata"], True)
        self.assertEqual(checks[1]["document_id_matches"], False)
        self.assertEqual(checks[1]["page_references_match_vector_metadata"], False)
        self.assertEqual(checks[2]["chunk_exists"], False)


if __name__ == "__main__":
    unittest.main()
