"""Tests of the operations host kit (``infrastructure/claude-cli/host``).

The kit is not part of the API package: it is installed root-owned on the host
the Claude CLI runs on, and runs on that host's Python. Its tests live here so
the unit job proves it on every change.
"""
