"""Unit tests for the image families: what each model accepts and how it bills (ADR-305)."""

from __future__ import annotations

import pytest

from src.domains.image_generation.families import (
    GEMINI_IMAGE_SIZES,
    GEMINI_NANO_BANANA,
    OPENAI_GPT_IMAGE,
    QWEN_IMAGE_3,
    resolve_image_family,
)
from src.domains.image_generation.sizing import ImageSize


@pytest.mark.unit
class TestResolveImageFamily:
    """A family is found by provider AND model; nothing else is servable."""

    @pytest.mark.parametrize(
        "model", ["gpt-image-1", "gpt-image-1-mini", "gpt-image-1.5", "gpt-image-2"]
    )
    def test_openai_gpt_image_models(self, model: str) -> None:
        assert resolve_image_family("openai", model) is OPENAI_GPT_IMAGE

    @pytest.mark.parametrize("model", ["qwen-image-3.0", "qwen-image-3.0-pro"])
    def test_qwen_image_3_models(self, model: str) -> None:
        assert resolve_image_family("qwen", model) is QWEN_IMAGE_3

    def test_gemini_nano_banana_2_1(self) -> None:
        assert resolve_image_family("gemini", "gemini-nano-banana-2.1") is GEMINI_NANO_BANANA

    @pytest.mark.parametrize(
        ("provider", "model"),
        [
            # Gemini image models whose sizes and tokens differ (a 0.5K tier on
            # 3.1 Flash Image, another token count on the Pro): not declared.
            ("gemini", "gemini-2.5-flash-image"),
            ("gemini", "gemini-3.1-flash-image"),
            ("gemini", "gemini-3-pro-image"),
            ("openai", "gemini-nano-banana-2.1"),
            # A Qwen image model on another API shape (async DashScope, other params).
            ("qwen", "qwen-image-plus"),
            # The right name under the wrong provider is not the same model.
            ("qwen", "gpt-image-2"),
            ("openai", "qwen-image-3.0-pro"),
            # A chat model.
            ("openai", "gpt-6-sol"),
        ],
    )
    def test_anything_else_is_not_servable(self, provider: str, model: str) -> None:
        assert resolve_image_family(provider, model) is None


@pytest.mark.unit
class TestOpenAIFamily:
    """OpenAI prices three sizes per image and bills an edit's input as tokens."""

    def test_accepts_its_priced_vocabulary(self) -> None:
        for quality in ("low", "medium", "high"):
            for size in ("1024x1024", "1536x1024", "1024x1536"):
                assert OPENAI_GPT_IMAGE.refusal(quality, size) is None

    def test_refuses_another_vendor_vocabulary_and_says_what_it_accepts(self) -> None:
        refusal = OPENAI_GPT_IMAGE.refusal("standard", "1024x1024")
        assert refusal is not None and "low, medium, high" in refusal
        refusal = OPENAI_GPT_IMAGE.refusal("low", "2048x2048")
        assert refusal is not None and "1024x1536" in refusal

    def test_has_no_billing_tier(self) -> None:
        assert OPENAI_GPT_IMAGE.tier_of(ImageSize(1024, 1024)) is None

    def test_does_not_bill_reference_images_per_image(self) -> None:
        assert OPENAI_GPT_IMAGE.bills_reference_images_per_image is False

    def test_fits_the_source_within_the_output(self) -> None:
        """OpenAI bills an input image by its tokens, which grow with its area."""
        output = ImageSize(1536, 1024)
        assert OPENAI_GPT_IMAGE.source_box(output) == output


@pytest.mark.unit
class TestQwenFamily:
    """Qwen accepts an area envelope and bills by an output-area tier."""

    @pytest.mark.parametrize(
        "size", ["1024x1024", "1536x1024", "1024x1536", "2048x2048", "2448x1632", "1632x2448"]
    )
    def test_accepts_the_six_offered_sizes(self, size: str) -> None:
        assert QWEN_IMAGE_3.refusal("standard", size) is None

    @pytest.mark.parametrize(
        ("size", "why"),
        [
            ("511x511", "area below 512x512"),
            ("2049x2049", "area above 2048x2048"),
            ("4096x480", "aspect beyond 8:1"),
        ],
    )
    def test_refuses_outside_the_documented_envelope(self, size: str, why: str) -> None:
        assert QWEN_IMAGE_3.refusal("standard", size) is not None, why

    def test_offers_one_quality(self) -> None:
        assert QWEN_IMAGE_3.qualities == ("standard",)
        assert QWEN_IMAGE_3.refusal("low", "1024x1024") is not None

    def test_refuses_a_malformed_size(self) -> None:
        assert QWEN_IMAGE_3.refusal("standard", "1024*1024") is not None

    @pytest.mark.parametrize(
        ("size", "tier"),
        [
            ("1024x1024", "1k"),
            ("1536x1024", "1k"),
            # The vendor's threshold is inclusive: area <= 2,250,000 is 1K.
            ("1500x1500", "1k"),
            ("1501x1500", "2k"),
            ("2048x2048", "2k"),
            ("2448x1632", "2k"),
        ],
    )
    def test_tier_follows_the_vendor_threshold(self, size: str, tier: str) -> None:
        assert QWEN_IMAGE_3.tier_of(ImageSize.parse(size)) == tier

    def test_bills_reference_images_per_image(self) -> None:
        assert QWEN_IMAGE_3.bills_reference_images_per_image is True

    def test_keeps_as_much_of_the_source_as_the_model_reads(self) -> None:
        """The vendor documents 2048 px per edge as its input ceiling, whatever the output."""
        assert QWEN_IMAGE_3.source_box(ImageSize(1024, 1024)) == ImageSize(2048, 2048)
        assert QWEN_IMAGE_3.source_max_bytes == 10 * 1024 * 1024


#: Rows of the vendor's table (ai.google.dev/gemini-api/docs/image-generation,
#: « Nano Banana 2.1 », read 2026-11-18): (ratio, 1K, 2K, 4K).
_GEMINI_TABLE: tuple[tuple[str, str, str, str], ...] = (
    ("1:1", "1024x1024", "2048x2048", "4096x4096"),
    ("1:4", "512x2048", "1024x4096", "2048x8192"),
    ("1:8", "384x3072", "768x6144", "1536x12288"),
    ("2:3", "848x1264", "1696x2528", "3392x5056"),
    ("3:2", "1264x848", "2528x1696", "5056x3392"),
    ("3:4", "896x1200", "1792x2400", "3584x4800"),
    ("4:1", "2048x512", "4096x1024", "8192x2048"),
    ("4:3", "1200x896", "2400x1792", "4800x3584"),
    ("4:5", "928x1152", "1856x2304", "3712x4608"),
    ("5:4", "1152x928", "2304x1856", "4608x3712"),
    ("8:1", "3072x384", "6144x768", "12288x1536"),
    ("9:16", "768x1376", "1536x2752", "3072x5504"),
    ("16:9", "1376x768", "2752x1536", "5504x3072"),
    ("21:9", "1584x672", "3168x1344", "6336x2688"),
)
_GEMINI_ROWS: tuple[tuple[str, str, str], ...] = tuple(
    (size, ratio, resolution)
    for ratio, *sizes in _GEMINI_TABLE
    for size, resolution in zip(sizes, ("1K", "2K", "4K"), strict=True)
)


@pytest.mark.unit
class TestGeminiNanoBananaFamily:
    """Gemini answers a size as (ratio, resolution), prices it by its resolution,
    and bills an edit's reference image in tokens."""

    def test_the_size_table_is_the_vendor_s(self) -> None:
        expected = {
            ImageSize.parse(size): (ratio, resolution) for size, ratio, resolution in _GEMINI_ROWS
        }
        assert dict(GEMINI_IMAGE_SIZES) == expected

    @pytest.mark.parametrize(("size", "ratio", "resolution"), _GEMINI_ROWS)
    def test_every_vendor_size_is_accepted_in_its_tier(
        self, size: str, ratio: str, resolution: str
    ) -> None:
        assert GEMINI_NANO_BANANA.refusal("standard", size) is None
        assert GEMINI_NANO_BANANA.tier_of(ImageSize.parse(size)) == resolution.lower()

    @pytest.mark.parametrize("size", ["1536x1024", "1024x1536", "512x512", "2000x2000"])
    def test_a_size_the_vendor_does_not_draw_is_refused(self, size: str) -> None:
        refusal = GEMINI_NANO_BANANA.refusal("standard", size)
        assert refusal is not None and "gemini_nano_banana" in refusal

    def test_its_one_quality_says_nothing_of_a_price(self) -> None:
        """The vendor has no quality setting: the size alone sets the price."""
        assert GEMINI_NANO_BANANA.qualities == ("standard",)
        refusal = GEMINI_NANO_BANANA.refusal("high", "1024x1024")
        assert refusal is not None and "standard" in refusal

    def test_a_reference_image_is_billed_in_tokens_not_per_image(self) -> None:
        assert GEMINI_NANO_BANANA.bills_reference_images_per_image is False
        refusal = GEMINI_NANO_BANANA.pricing_refusal("standard", "1024x1024", has_input_price=True)
        assert refusal is not None and "must be empty" in refusal

    def test_the_source_fits_the_output_and_the_request_ceiling(self) -> None:
        """A whole request is capped at 20 MB; base64 inflates the image by a third."""
        assert GEMINI_NANO_BANANA.source_box(ImageSize(1264, 848)) == ImageSize(1264, 848)
        assert GEMINI_NANO_BANANA.source_max_bytes * 4 / 3 < 20_000_000


@pytest.mark.unit
class TestPricingRefusal:
    """A pricing row states the reference-image price its vendor bills — no more, no less."""

    def test_qwen_requires_the_reference_image_price(self) -> None:
        refusal = QWEN_IMAGE_3.pricing_refusal("standard", "1024x1024", has_input_price=False)
        assert refusal is not None and "required" in refusal
        assert QWEN_IMAGE_3.pricing_refusal("standard", "1024x1024", has_input_price=True) is None

    def test_openai_refuses_a_reference_image_price(self) -> None:
        refusal = OPENAI_GPT_IMAGE.pricing_refusal("low", "1024x1024", has_input_price=True)
        assert refusal is not None and "must be empty" in refusal
        assert OPENAI_GPT_IMAGE.pricing_refusal("low", "1024x1024", has_input_price=False) is None

    def test_the_vocabulary_is_checked_first(self) -> None:
        refusal = QWEN_IMAGE_3.pricing_refusal("low", "1024x1024", has_input_price=True)
        assert refusal is not None and "Quality 'low'" in refusal
