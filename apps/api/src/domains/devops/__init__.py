"""Operations runs: what an administrator asks the Claude CLI to do on a host, kept durably.

A run is recorded before it starts and settled from the host's own verdict, so
its answer survives the connection that asked for it, the worker that followed
it and — when the action restarts LIA itself — the API process (ADR-408).
"""
