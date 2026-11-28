"""The voice a rehearsal speaks with: ONE door, for every provider and both openings.

A language session speaks the practised language in a voice of that language,
and plays its character in a voice of that character's gender. Without the
first it inherited the voice the person chose for their everyday sessions, in
their own language, and spoke the practised one with that accent (heard
2026-11-25: Spanish with a French accent) — on three vendors out of four a voice
is bound to the language it was made in, each in its own words. Without the
second, a woman of the quarter spoke in a man's voice (heard the same day).

The provider decides, from what its vendor declares (``LanguageVoices``); a
Theatre rehearsal keeps the ordinary voice. The opening and the delayed offer
exchange both come here with the session's content, so the character they play
and the setup digest are the same at both.
"""

from dataclasses import replace

from src.core.training import VoiceGender
from src.domains.language_learning import catalog
from src.domains.live.providers import (
    ORDINARY_VOICE,
    IsolatedAgents,
    LanguageVoice,
    LanguageVoices,
    LiveProvider,
    LiveSetupInputs,
)
from src.domains.training.schemas import AttemptContent


def partner_gender(content: AttemptContent) -> VoiceGender | None:
    """The gender of the character a language session's partner plays, where one is declared.

    A character of the quarter declares its own (the catalogue). A partner a
    situation card invented is declared by the card's writer, who alone knows
    who speaks. A card written before it was asked, and a session with no card,
    declare none: the language alone then decides the voice.
    """
    profile = content.preparation.immersion
    if profile is None:
        return None
    if profile.npc is not None:
        return catalog.voice_gender(profile.npc)
    return content.card.partner_gender if content.card is not None else None


async def practised_voice(
    provider: LiveProvider,
    api_key: str,
    inputs: LiveSetupInputs,
    content: AttemptContent,
) -> LanguageVoice:
    """The voice a rehearsal speaks with, and whether its vendor declares it for the language.

    Args:
        provider: The session's provider.
        api_key: The person's key.
        inputs: The rehearsal's setup, naming the person's own voice (and, for
            an agent-bound provider, their agent as its model).
        content: The session: its frozen language profile, when it has one,
            and the character it plays.

    Returns:
        The ordinary voice for a rehearsal outside a practised language; the
        provider's answer otherwise.
    """
    profile = content.preparation.immersion
    if profile is None or not isinstance(provider, LanguageVoices):
        return ORDINARY_VOICE
    return await provider.language_voice(api_key, inputs, profile.variant, partner_gender(content))


async def spoken_setup(
    provider: LiveProvider,
    api_key: str,
    inputs: LiveSetupInputs,
    content: AttemptContent,
) -> tuple[LiveSetupInputs, LanguageVoice]:
    """The setup a rehearsal opens with, in the voice it speaks.

    A provider whose session names its voice takes it in the setup. One whose
    sessions run on an agent keeps its setup: the voice is written on the empty
    agent it rehearses on (``live_agent.prepare_rehearsal_agent``).

    Returns:
        The setup, and the voice it speaks with.
    """
    spoken = await practised_voice(provider, api_key, inputs, content)
    if spoken.voice is None or isinstance(provider, IsolatedAgents):
        return inputs, spoken
    return replace(inputs, voice=spoken.voice), spoken
