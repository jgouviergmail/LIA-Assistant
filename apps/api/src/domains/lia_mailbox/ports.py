"""What LIA's own mailbox offers the kernels that cannot import it (spec 2026-12-23).

Two kernels of ``domains/shared`` read this domain and import no domain:

- ``lia_own_mail``: the listers of the person's mailbox ask which address is LIA's, so
  what LIA exchanged with the person by e-mail is not read back as their mail;
- ``connector_unlink``: the unlink of a connector asks what leaves with it — for the
  mailbox, what the account exchanged through it and the label naming this instance.

Each port is installed by its owner, explicitly and at startup (an already-imported
module wires nothing, ADR-270), and each owner proves its port took it: the boot refuses
a mute seam (``startup/registries.py``).
"""

from __future__ import annotations

from src.domains.lia_mailbox.accounts import install_lia_address_port
from src.domains.lia_mailbox.disconnection import install_unlink_part

__all__ = ["install_ports"]


def install_ports() -> None:
    """Install every port of this domain, each proving it was taken.

    Raises:
        StartupCompletenessError: A port holds nothing after its installation.
    """
    install_lia_address_port()
    install_unlink_part()
