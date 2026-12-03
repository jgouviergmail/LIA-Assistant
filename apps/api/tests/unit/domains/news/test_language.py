"""A source outside the UI languages must not be misclassified into one of them."""

import asyncio

import pytest

pytestmark = pytest.mark.unit


async def test_unrestricted_classifier_recognizes_portuguese_and_japanese() -> None:
    from src.infrastructure.web_content.language import identify_language

    portuguese, japanese = await asyncio.gather(
        identify_language(
            "Os investigadores apresentaram os resultados das observações científicas. Ainda são necessários novos estudos para confirmar a descoberta."
        ),
        identify_language(
            "研究者たちは新しい観測結果を発表しました。しかし、この発見を確認するためには、さらに詳しい調査と追加の実験が必要です。観測データの分析はまだ続いています。"
        ),
    )
    assert portuguese.language == "pt" and portuguese.confidence >= 0.9
    assert japanese.language == "ja" and japanese.confidence >= 0.9


async def test_insufficient_evidence_is_unknown_without_a_language_default() -> None:
    from src.infrastructure.web_content.language import identify_language

    evidence = await identify_language("1234 🚀")
    assert evidence.language is None and evidence.reason == "insufficient_text"


@pytest.mark.parametrize("confidence", [float("nan"), float("inf"), -0.1, 1.1])
async def test_an_invalid_classifier_score_never_certifies_an_original(
    monkeypatch: pytest.MonkeyPatch, confidence: float
) -> None:
    from src.infrastructure.web_content import language

    class BrokenClassifier:
        def classify(self, text: str) -> tuple[str, float]:
            return "fr", confidence

    monkeypatch.setattr(language, "_classifier", lambda: BrokenClassifier())
    evidence = await language.identify_language(
        "Un texte suffisamment long pour dépasser la limite de lettres du détecteur."
    )
    assert evidence.language is None and evidence.candidate_language is None
    assert evidence.reason == "uncertain"
