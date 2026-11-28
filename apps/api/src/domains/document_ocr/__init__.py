"""Reading by OCR what a document holds as pictures (owner request 2026-11-26).

A scanned PDF page, a photographed page, a Word file of pasted scans: their words are pictures, and
no text extractor reads them. This domain renders those pictures (``pages``) and has the
``document_ocr`` slot transcribe them, one page per call (``transcription``). It depends on ``core``,
``infrastructure`` and ``usage_limits`` alone: the knowledge spaces, the agent's tools and the
attachments read through the one door built on it (``rag_spaces/document_reading``), never the
other way, so no domain cycle closes (F009).
"""
