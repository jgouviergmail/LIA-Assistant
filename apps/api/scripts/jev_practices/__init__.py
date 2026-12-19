"""Measurement campaign of 2026-12-15: LIA's JEV questions against the vendor's current practice.

A MEASUREMENT, never a gate. It asks the instance's decision provider through the
documented System One request (Choice, Noul AND Score, which the application's
transport does not carry yet), on synthetic corpora only, and settles every billed
request in the instance ledger: no account pays for a qualification.

Run inside a one-off container of the dev API image, which holds the configuration,
the key and the tariff, without starting the application or its schedulers::

    docker compose -f docker-compose.dev.yml run --rm --no-deps -T --entrypoint python \
        api -m scripts.jev_practices.run --exp memory_pin --dry-run

Every row keeps the RAW answers, so an analysis is redone without paying again
(``python -m scripts.jev_practices.analyze --exp memory_pin``).
"""
