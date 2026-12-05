"""The environment LIA itself sets in a sandbox run — its names, in one place.

The launchers set them (``executor.egress_args`` for a run that reaches the
network, ``SkillScriptExecutor`` and ``command_sandbox.build_command_argv`` for
the run itself); a key a person types for a skill is never given one of these
names (``skills/keys.py``): it would replace the proxy, a trusted CA or the
run's home.
"""

from __future__ import annotations

from typing import Final

#: Every variable a client in the sandbox reads its trusted CA from.
CA_VARIABLES: Final = (
    "SSL_CERT_FILE",
    "REQUESTS_CA_BUNDLE",
    "CURL_CA_BUNDLE",
    "NODE_EXTRA_CA_CERTS",
    "GIT_SSL_CAINFO",
    "PIP_CERT",
)

#: Every variable LIA itself sets in a container run. A test holds this set to
#: what the launchers actually set (``tests/unit/domains/skills/test_keys.py``).
SANDBOX_OWN_ENV: Final = frozenset(
    {
        "HTTPS_PROXY",
        "NODE_USE_ENV_PROXY",
        *CA_VARIABLES,
        "SKILL_NAME",
        "HOME",
        "PYTHONPATH",
        "npm_config_offline",
    }
)

__all__ = ["CA_VARIABLES", "SANDBOX_OWN_ENV"]
