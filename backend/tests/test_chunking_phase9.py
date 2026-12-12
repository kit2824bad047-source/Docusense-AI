import unittest

from app.services.chunking_service import ChunkingService


def build_chunks(text, chunk_size=120, overlap=20, pages=None, file_type="TXT"):
    service = ChunkingService.__new__(ChunkingService)
    extraction = {"extracted_text": text}
    return service._build_chunks(
        extraction,
        pages or [],
        file_type,
        {"name": "sample.txt"},
        "document-1",
        {"chunk_size": chunk_size, "chunk_overlap": overlap},
    )


class ChunkingPhase9Tests(unittest.TestCase):
    def test_keeps_short_paragraphs_together(self):
        chunks = build_chunks("First paragraph.\n\nSecond paragraph.", chunk_size=80)

        self.assertEqual(len(chunks), 1)
        self.assertEqual(chunks[0]["text"], "First paragraph.\n\nSecond paragraph.")

    def test_detects_section_headings_and_metadata(self):
        text = (
            "INTRODUCTION\n"
            + ("The opening section explains the purpose of this document. " * 3)
            + "\n\nSCOPE\n"
            + ("This section defines the scope and boundaries of the material. " * 3)
        )
        chunks = build_chunks(text, chunk_size=120, overlap=15)

        self.assertTrue(any(chunk["section_title"] == "INTRODUCTION" for chunk in chunks))
        self.assertTrue(any(chunk["section_title"] == "SCOPE" for chunk in chunks))

    def test_preserves_pdf_page_references(self):
        pages = [
            {"page": 1, "text": "First page evidence."},
            {"page": 2, "text": "Second page evidence."},
        ]
        chunks = build_chunks("", chunk_size=100, pages=pages, file_type="PDF")

        self.assertEqual(len(chunks), 1)
        self.assertEqual(chunks[0]["source_pages"], [1, 2])

    def test_adjacent_chunks_retain_configured_overlap(self):
        text = " ".join(f"word{index}" for index in range(40))
        chunks = build_chunks(text, chunk_size=80, overlap=20)

        self.assertGreater(len(chunks), 1)
        self.assertTrue(set(chunks[0]["text"].split()) & set(chunks[1]["text"].split()))

    def test_deduplicates_chunks_and_preserves_required_metadata(self):
        chunks = build_chunks("Alpha beta gamma. Alpha beta gamma.", chunk_size=21, overlap=0)

        normalized = [chunk["text"].casefold() for chunk in chunks]
        self.assertEqual(len(chunks), 1)
        self.assertEqual(len(normalized), len(set(normalized)))
        self.assertTrue(all(
            chunk["document_id"] == "document-1"
            and chunk["filename"] == "sample.txt"
            and chunk["chunk_id"]
            and chunk["chunking_config_version"] == "phase9-v1"
            for chunk in chunks
        ))


if __name__ == "__main__":
    unittest.main()
