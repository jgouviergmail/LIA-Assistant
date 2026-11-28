"""Installed consumers declare authority and model roles without fallback to Theatre."""

from dataclasses import replace

import pytest

from src.core import training_live
from src.core.exceptions import BaseAPIException
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.shared import training_lifecycle, training_mail
from src.domains.training import features
from src.domains.training.lifecycle import NativeTrainingLifecycle
from src.domains.training.live_ownership import NativeTrainingAuthority
from src.domains.training.mail_adoption import NativeTrainingMail
from src.domains.training.types import TrainingFeature
from src.infrastructure.startup.errors import StartupCompletenessError
from src.infrastructure.startup.registries import init_training_lifecycle

pytestmark = pytest.mark.unit


def test_installed_policy_has_distinct_native_roles_and_explicit_capability() -> None:
    features.assert_training_policies()
    policy = features.training_policy(TrainingFeature.THEATRE)
    assert policy.capability is PlatformCapability.THEATRE
    assert policy.slot_for("actor") != policy.slot_for("feedback")
    with pytest.raises(ValueError, match="training_unknown_model_role"):
        policy.slot_for("tool")
    policy.require_source("workboard_ticket")
    with pytest.raises(BaseAPIException):
        policy.require_source("profile")


def test_missing_or_incoherent_policy_refuses_startup(monkeypatch: pytest.MonkeyPatch) -> None:
    policy = features.training_policy(TrainingFeature.THEATRE)
    installed = dict(features.POLICIES)
    monkeypatch.setattr(features, "POLICIES", {})
    with pytest.raises(ValueError, match="training_policy_registry_incomplete"):
        features.assert_training_policies()
    monkeypatch.setattr(
        features,
        "POLICIES",
        {
            **installed,
            TrainingFeature.THEATRE: replace(policy, slot_for=lambda purpose: "theatre_actor"),
        },
    )
    with pytest.raises(ValueError, match="training_policy_incoherent"):
        features.assert_training_policies()


def test_missing_native_live_authority_stops_boot(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(training_lifecycle, "_lifecycle", NativeTrainingLifecycle())
    monkeypatch.setattr(training_mail, "_adoption", NativeTrainingMail())
    monkeypatch.setattr(training_live, "_authority", NativeTrainingAuthority())
    init_training_lifecycle()
    monkeypatch.setattr(training_live, "_authority", None)
    with pytest.raises(StartupCompletenessError, match="training_registry_incomplete"):
        init_training_lifecycle()
