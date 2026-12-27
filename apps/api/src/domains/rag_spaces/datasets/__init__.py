"""Datasets transcribed from the documents of a knowledge space, checked against them.

A request about EVERYTHING a set of documents holds (every line of every invoice, every score
of every sheet) cannot be served by a model that reads the documents and writes the answer:
it summarises (measured 2026-12-23: a page writer handed thirteen whole documents showed 75 %
of their values and 30 % of their long sentences). The data is transcribed instead, document
by document, into ONE record type decided for the set, and CODE holds each transcription to
its document, line by line. What consumes the dataset (a page, a file, an answer) then reads
it by reference and sorts it for its own need.
"""
