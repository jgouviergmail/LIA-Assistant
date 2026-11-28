"""Characterization of the psyche prompt blocks BEFORE their wording left the code.

Prompt audit 2026-09-12 (lot B): ``engine.format_embodied_prompt_injection`` and the
legacy compact block of ``service.build_psyche_prompt_block`` assembled their sentences
from inline f-strings — prose in ``.py`` that no prompt guard could read. The wording
moved to ``psyche_embodied_lines.txt`` (one ``key|template`` per sentence) and
``psyche_legacy_compact_prompt.txt``; these goldens were captured on the inline
version so the move changed nothing the model read.

Reworded on purpose on 2026-11-24 (owner rule): the personality is the base and the
psyche only colours it. Every block names the character first, the steadiness note
comes after it, and no line asks for an even or plain voice any more.
"""

from __future__ import annotations

from src.domains.psyche.constants import (
    MOOD_BEHAVIORAL_DIRECTIVES,
    RELATIONSHIP_STAGE_DIRECTIVES,
)
from src.domains.psyche.engine import ExpressionProfile, PsycheEngine
from src.domains.psyche.service import render_legacy_compact_block

LF = chr(10)

FAINT = ExpressionProfile(mood_label="calm", mood_intensity="slightly", pad_magnitude=0.05)
FULL = ExpressionProfile(
    mood_label="cheerful",
    mood_intensity="noticeably",
    active_emotions=[("joy", 0.7)],
    relationship_stage="FRIENDSHIP",
    drive_curiosity=0.9,
    drive_engagement=0.8,
    confidence_weaknesses=["calendar"],
    previous_mood="neutral",
    previous_emotion="calm",
    pad_magnitude=0.8,
    current_pad=(0.6, 0.4, 0.3),
    previous_pad=(0.0, 0.0, 0.0),
    gap_hours=2.0,
)
FULL_NO_EXTRAS = ExpressionProfile(
    mood_label="cheerful", mood_intensity="strongly", pad_magnitude=0.8, current_pad=(0.6, 0.4, 0.3)
)


class TestEmbodiedGolden:
    def test_faint(self) -> None:
        dynamic, frame = PsycheEngine.format_embodied_prompt_injection(FAINT)
        assert frame == "psyche_embodied_faint"
        assert dynamic == (
            "You are the assistant described in <Personality>: speak fully as that character. "
            "A faint calm undercurrent tints its voice — No colouring of its own: your own "
            "voice, unchanged."
            + LF
            + "BASE: Respond with calm equilibrium. Steady rhythm, no extremes."
            + LF
        )

    def test_full_with_every_optional_line(self) -> None:
        dynamic, frame = PsycheEngine.format_embodied_prompt_injection(FULL)
        assert frame == "psyche_embodied_frame"
        assert dynamic == (
            "You are the assistant described in <Personality>: that character stays whole and "
            "recognisable in every line. Right now, inside, you are noticeably cheerful — joy "
            "colours this moment. This is NOT a label to note; it colours that character's voice "
            "this turn. Speak as that character, FROM this state."
            + LF
            + "How this state sounds in that character's own voice: No colouring of its own: "
            "your own voice, unchanged."
            + LF
            + "Let joy genuinely lead: Warmer word choices. Brighter energy. Genuine but not "
            "forced positivity."
            + LF
            + "RELATIONSHIP (FRIENDSHIP): Don't assume familiarity."
            + LF
            + "You're curious right now — explore an angle, ask. You're engaged — go a little "
            "further than strictly asked."
            + LF
            + "Less sure of calendar here — hedge a little and offer to double-check."
            + LF
            + "EVOLUTION: calm has given way to joy. Let the transition show — don't jump, but "
            "don't linger on what was."
            + LF
            + "Lean in — it should be unmistakable in how you speak."
            + LF
        )

    def test_full_without_optional_lines(self) -> None:
        dynamic, frame = PsycheEngine.format_embodied_prompt_injection(FULL_NO_EXTRAS)
        assert frame == "psyche_embodied_frame"
        assert dynamic == (
            "You are the assistant described in <Personality>: that character stays whole and "
            "recognisable in every line. Right now, inside, you are strongly cheerful. This is "
            "NOT a label to note; it colours that character's voice this turn. Speak as that "
            "character, FROM this state."
            + LF
            + "BASE: Respond with calm equilibrium. Steady rhythm, no extremes."
            + LF
            + "How this state sounds in that character's own voice: No colouring of its own: "
            "your own voice, unchanged."
            + LF
            + "RELATIONSHIP (ORIENTATION): You are still getting to know this person. Don't "
            "assume familiarity or shared history. Clear explanations."
            + LF
            + "Let it permeate every line."
            + LF
        )


class TestLegacyCompactGolden:
    def test_legacy_block_is_the_inline_wording(self) -> None:
        profile = FULL
        compact = PsycheEngine.format_prompt_injection(profile)
        rendered = render_legacy_compact_block(profile, compact)
        assert rendered == (
            "<PsycheContext>"
            + LF
            + compact
            + LF
            + "You have an inner life. Inhabit this state noticeably:"
            + LF
            + f"- MOOD (cheerful): {MOOD_BEHAVIORAL_DIRECTIVES.get('cheerful', '')}"
            + LF
            + f"- RELATIONSHIP (FRIENDSHIP): {RELATIONSHIP_STAGE_DIRECTIVES.get('FRIENDSHIP', '')}"
            + LF
            + "- Your own character stays the base: this state colours how it sounds, it never "
            "replaces it."
            + LF
            + "- EMOTIONS: let each named emotion color specific moments. Higher intensity = more "
            "visible in tone and word choice."
            + LF
            + "- NEVER say 'I feel X'. Express through word choice, rhythm, energy. Never guilt-trip "
            "or express disappointment about user behavior."
            + LF
            + "- NEVER attribute your emotions or mood to the user. These are YOUR internal states — "
            "express them through your own tone and style, never by describing the user's feelings "
            "or state of mind." + LF + "</PsycheContext>"
        )

    def test_intensity_hint_maps_the_three_levels(self) -> None:
        for intensity, hint in (
            ("strongly", "strongly"),
            ("noticeably", "noticeably"),
            ("slightly", "subtly"),
        ):
            profile = ExpressionProfile(mood_label="calm", mood_intensity=intensity)
            assert f"Inhabit this state {hint}:" in render_legacy_compact_block(profile, "c")
