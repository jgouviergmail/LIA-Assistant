"""Weather alerts: thresholds a person sets on their places' weather, and the authorities' warnings.

A deterministic domain (no model call): a sweep reads the weather of the person's
places, evaluates their rules and the official alerts, and notifies them once per
fact (owner request 2026-11-20, after the weather POC's « Alertes »).
"""
