"""Tests for notification source hyperlinks (ADR-131)."""

import pytest

from src.core.i18n_drafts import label_separator
from src.core.i18n_proactive import ProactiveMessages
from src.domains.agents.display.plain_text import markdown_links_to_plain
from src.domains.interests.sources import (
    build_sources_block,
    sources_block_links,
    sources_block_urls,
    without_sources_block,
)


@pytest.mark.unit
class TestBuildSourcesBlock:
    def test_builds_markdown_links_with_domain_labels(self) -> None:
        block = build_sources_block(
            ["https://www.lemonde.fr/article-123", "https://arxiv.org/abs/2501.1"],
            language="fr",
            max_links=3,
        )
        assert "[lemonde.fr](https://www.lemonde.fr/article-123)" in block
        assert "[arxiv.org](https://arxiv.org/abs/2501.1)" in block
        assert block.startswith("\n\n")
        assert "Sources" in block

    def test_caps_and_dedupes(self) -> None:
        urls = [f"https://site{n}.com/x" for n in range(5)] + ["https://site0.com/x"]
        block = build_sources_block(urls, language="en", max_links=2)
        assert block.count("](") == 2

    def test_invalid_urls_skipped_and_empty_cases(self) -> None:
        assert build_sources_block([], "fr", 3) == ""
        assert build_sources_block(["not-a-url", "ftp://x/y"], "fr", 3) == ""
        assert build_sources_block(["https://ok.com/a"], "fr", 0) == ""

    def test_zh_cn_label(self) -> None:
        block = build_sources_block(["https://ok.com/a"], language="zh-CN", max_links=3)
        assert "来源" in block

    @pytest.mark.parametrize("language", ["fr", "en", "zh-CN"])
    def test_the_label_joins_the_links_with_the_reader_s_punctuation(self, language: str) -> None:
        """A French no-break space, an English colon, a full-width Chinese one."""
        block = build_sources_block(["https://ok.com/a"], language=language, max_links=3)
        label = ProactiveMessages.sources_label(language)

        assert block == f"\n\n{label}{label_separator(language)}[ok.com](https://ok.com/a)"


@pytest.mark.unit
class TestReadingTheBlockBack:
    """What a delivered notification linked is read back from the block it was sent with."""

    @pytest.mark.parametrize("language", ["en", "fr", "zh-CN"])
    def test_the_addresses_a_notification_linked_are_read_back_in_order(
        self, language: str
    ) -> None:
        urls = ["https://www.example.org/a?utm_source=feed", "https://example.net/b_(c)"]
        message = "The message.\n\nIts second paragraph."
        delivered = message + build_sources_block(urls, language=language, max_links=3)

        assert sources_block_urls(delivered) == urls
        assert without_sources_block(delivered) == message

    @pytest.mark.parametrize(
        "content",
        [
            "A message with no block.",
            "A message.\n\nWhose last paragraph [cites](https://example.org) in prose,\nover two lines.",
            "",
        ],
        ids=["no_block", "a_link_in_a_paragraph_of_its_own", "empty"],
    )
    def test_a_message_sent_without_a_block_linked_nothing(self, content: str) -> None:
        assert sources_block_urls(content) == []
        assert sources_block_links(content) == []

    @pytest.mark.parametrize("language", ["en", "fr", "zh-CN"])
    def test_each_link_is_read_back_named_by_its_site_the_first_one_included(
        self, language: str
    ) -> None:
        urls = ["https://www.example.org/a", "https://example.net/b"]
        delivered = "The message." + build_sources_block(urls, language=language, max_links=3)

        # The first link follows the block's label: its name is still its site alone.
        assert sources_block_links(delivered) == [
            ("example.org", "https://www.example.org/a"),
            ("example.net", "https://example.net/b"),
        ]

    def test_a_link_that_is_no_web_address_is_never_read_back(self) -> None:
        delivered = (
            "The message.\n\nSources: [ok.org](https://ok.org/a) · [bad](javascript:alert(1)http)"
        )

        assert sources_block_links(delivered) == [("ok.org", "https://ok.org/a")]


@pytest.mark.unit
class TestMarkdownLinksToPlain:
    def test_converts_links_for_push_channels(self) -> None:
        text = (
            "Great read.\n\nSources : [lemonde.fr](https://lemonde.fr/a)"
            " · [arxiv.org](https://arxiv.org/b)"
        )
        plain = markdown_links_to_plain(text)
        assert "[" not in plain
        assert "](" not in plain
        assert "lemonde.fr (https://lemonde.fr/a)" in plain
        assert "arxiv.org (https://arxiv.org/b)" in plain

    def test_plain_text_untouched(self) -> None:
        assert markdown_links_to_plain("no links here") == "no links here"
