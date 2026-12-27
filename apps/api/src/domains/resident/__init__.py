"""An ordinary account lived in by a model (spec 2026-12-22).

An administrator declares an account lived in; a model then lives there by sessions it
paces itself. This domain holds its state, its sessions, its notebook and its wake. It
never imports ``agents``: it reaches the chat's turn through a port installed at boot
(``infrastructure/resident/assistant_gateway.py``).
"""
