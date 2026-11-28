"""Every selected card is drawn in view: no collection folds behind « See more ».

Owner request 2026-11-25 (ADR-332): five mails showed three, the other two behind
a « See more (2) » disclosure. The answer's cards already stand under one
disclosure; inside it, each selected record is drawn.
"""

import pytest

from src.domains.agents.display.config import DisplayConfig
from src.domains.agents.display.html_renderer import HtmlRenderer

pytestmark = pytest.mark.unit

_COUNT = 10


@pytest.mark.parametrize("multi", [False, True])
@pytest.mark.parametrize("requested", [1, 10])
def test_every_selected_message_is_drawn_in_view(multi: bool, requested: int) -> None:
    items = [
        {
            "subject": f"Envelope {index:02d}",
            "from": "Sender <sender@example.test>",
            "snippet": f"Received excerpt {index:02d}",
            "body": f"Complete body {index:02d}",
            "_lia_card_ref": f"message-{index}",
        }
        for index in range(_COUNT)
    ]
    config = DisplayConfig(language="en", max_items_per_domain=requested)
    renderer = HtmlRenderer()
    data = {"emails": items}
    html = (
        renderer.render_multi({"emails": data}, config)
        if multi
        else renderer.render("emails", data, config)
    )
    assert "lia-card-collection" not in html
    assert html.count('class="lia-card lia-email') == _COUNT
    for index in range(_COUNT):
        assert f"Envelope {index:02d}" in html
        assert f"Complete body {index:02d}" in html
        assert f'data-card-ref="message-{index}"' in html


def test_no_family_folds_its_cards_past_the_display_limit() -> None:
    items = [{"summary": f"Calendar {index}"} for index in range(_COUNT)]
    html = HtmlRenderer().render(
        "calendars", {"calendars": items}, DisplayConfig(language="en", max_items_per_domain=2)
    )
    assert "lia-card-collection" not in html
    for index in range(_COUNT):
        assert f"Calendar {index}" in html
