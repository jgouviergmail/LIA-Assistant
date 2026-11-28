"""A guide is read whole or refused with a reason; every broadcast it keeps is true to its source.

The fixtures reproduce the shapes measured in the qualified guides on 2026-11-26:
xmltvfr.fr's DOCTYPE and ``<span>Inédit</span>`` category, ``http`` images on
declared hosts, CSA ratings, ``xmltv_ns`` episodes, and epg.pw's China wall time
behind a ``+0000`` offset.
"""

from __future__ import annotations

import gzip
from dataclasses import replace
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from src.domains.media.tv_genres import TvGenre
from src.domains.media.tv_normalization import (
    episode_numbers,
    image_url,
    production_year,
    rating_age,
    read_instant,
)
from src.domains.media.tv_sources import TimestampPolicy, TvSource, tv_source
from src.domains.media.xmltv_parser import CREDIT_ROLES, TvBatch, XmltvReadError, parse_batches

pytestmark = pytest.mark.unit

PARIS = ZoneInfo("Europe/Paris")
SHANGHAI = ZoneInfo("Asia/Shanghai")
NOW = datetime(2026, 11, 26, 12, 0, tzinfo=UTC)

_GUIDE = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE tv SYSTEM "xmltv.dtd">
<tv generator-info-name="test">
  <channel id="TF1.fr">
    <display-name>TF1</display-name>
    <icon src="https://www.programme-tv.net/logo/tf1.png" />
  </channel>
  <channel id="France2.fr"><display-name>France 2</display-name></channel>
  <programme start="20261126201000 +0100" stop="20261126220500 +0100" channel="TF1.fr">
    <title lang="fr">Le film du soir</title>
    <desc lang="fr">Un  film
      sur deux lignes.</desc>
    <credits><director>Une Réalisatrice</director><actor role="X">Un Acteur</actor></credits>
    <date>2024</date>
    <category lang="fr">Film</category>
    <category lang="fr">&lt;span style="color:#FF2F79"&gt;Inédit&lt;/span&gt;</category>
    <icon src="http://static-cdn.tv.sfr.net/data/img/1.jpg" />
    <country>France</country>
    <rating system="CSA"><value>-12</value></rating>
    <star-rating><value>3/5</value></star-rating>
    <subtitles type="teletext" />
  </programme>
  <programme start="20261126220500 +0100" stop="20261126230000 +0100" channel="France2.fr">
    <title>Une série</title>
    <sub-title>Le retour</sub-title>
    <category>Série Policière</category>
    <episode-num system="xmltv_ns">1.4.</episode-num>
    <previously-shown />
    <icon src="https://elsewhere.example/img.jpg" />
  </programme>
  <programme start="20261126230000 +0100" stop="20261126225900 +0100" channel="TF1.fr">
    <title>Fin avant le début</title>
  </programme>
  <programme start="20261126000000 +0100" stop="20261127000000 +0100" channel="TF1.fr">
    <title>Un jour entier</title>
  </programme>
  <programme start="20261126230000 +0100" stop="20261126233000 +0100" channel="Unknown.fr">
    <title>Chaîne non déclarée</title>
  </programme>
  <programme start="20261126233000 +0100" stop="20261127000000 +0100" channel="TF1.fr">
    <title>   </title>
  </programme>
</tv>
"""


def _france() -> TvSource:
    source = tv_source("FR")
    assert source is not None
    return source


def _batches(
    xml: str, source: TvSource, *, batch_size: int = 100, zone: ZoneInfo = PARIS
) -> list[TvBatch]:
    data = gzip.compress(xml.encode("utf-8"))
    return list(parse_batches(data, source, zone=zone, now=NOW, batch_size=batch_size))


def test_a_guide_keeps_every_true_fact_and_counts_what_it_refuses() -> None:
    (batch,) = _batches(_GUIDE, _france())

    assert [channel.source_id for channel in batch.channels] == ["TF1.fr", "France2.fr"]
    assert batch.channels[0].logo_url == "https://www.programme-tv.net/logo/tf1.png"
    # The TNT file IS the main set, in file order.
    assert [channel.rank for channel in batch.channels] == [0, 1]
    film, series = batch.broadcasts
    assert film.start_at == datetime(2026, 11, 26, 19, 10, tzinfo=UTC)
    assert film.stop_at == datetime(2026, 11, 26, 21, 5, tzinfo=UTC)
    assert film.description == "Un film sur deux lignes."
    assert film.genre is TvGenre.MOVIE
    # « Inédit » is a mark, not a category: the flag carries it.
    assert film.categories == ("Film",)
    assert film.is_new is True
    # An http image on a declared host is read over https.
    assert film.image_url == "https://static-cdn.tv.sfr.net/data/img/1.jpg"
    assert (film.rating_system, film.rating_value, film.age_rating) == ("CSA", "-12", 12)
    assert film.star_rating == "3/5"
    assert film.year == 2024
    assert film.countries == ("France",)
    assert film.credits == {"director": ("Une Réalisatrice",), "actor": ("Un Acteur",)}
    assert film.has_subtitles is True
    assert film.title_folded == "le film du soir"

    assert (series.season, series.episode) == (2, 5)
    assert series.genre is TvGenre.SERIES
    assert series.is_rerun is True
    # An image on a host the source does not declare is dropped.
    assert series.image_url is None
    assert "le retour" in series.search_folded

    assert batch.skipped == {
        "implausible_duration": 2,
        "unknown_channel": 1,
        "untitled": 1,
    }


def test_a_guide_s_guests_and_producers_are_kept_and_roles_nobody_names_are_not() -> None:
    """The roles the page can name, in its order; a composer or an editor has no heading."""
    xml = """<tv><channel id="TF1.fr"><display-name>TF1</display-name></channel>
    <programme start="20261126201000 +0100" stop="20261126220500 +0100" channel="TF1.fr">
    <title>Le Grand Débat</title>
    <credits><producer>Une Productrice</producer><guest>Une Invitée</guest>
    <presenter>Un Animateur</presenter><guest>Un Invité</guest><composer>Un Compositeur</composer>
    <editor>Une Monteuse</editor><writer>Une Autrice</writer></credits></programme></tv>"""

    (batch,) = _batches(xml, _france())

    (show,) = batch.broadcasts
    assert show.credits == {
        "presenter": ("Un Animateur",),
        "guest": ("Une Invitée", "Un Invité"),
        "writer": ("Une Autrice",),
        "producer": ("Une Productrice",),
    }
    # Kept in the section's own order, whatever order the guide wrote them in.
    assert list(show.credits) == [role for role in CREDIT_ROLES if role in show.credits]


def test_a_guide_writing_local_time_behind_a_utc_offset_is_read_in_its_country_zone() -> None:
    china = tv_source("CN")
    assert china is not None and china.timestamp_policy is TimestampPolicy.NAIVE_LOCAL
    xml = """<tv><channel id="545945"><display-name>CCTV-13 新闻</display-name></channel>
    <channel id="999999"><display-name>地方台</display-name></channel>
    <programme start="20261126190000 +0000" stop="20261126193000 +0000" channel="545945">
    <title lang="zh">新闻联播</title><date>20261126</date></programme></tv>"""

    (batch,) = _batches(xml, china, zone=SHANGHAI)

    (news,) = batch.broadcasts
    assert news.start_at == datetime(2026, 11, 26, 11, 0, tzinfo=UTC)
    # epg.pw writes the airing day in <date>: it is not a production year.
    assert news.year is None
    # A ranked channel keeps its declared rank; one the source does not rank is no main channel.
    assert batch.channels[0].rank == china.main_channel_ids.index("545945")
    assert batch.channels[1].rank is None


def test_a_guide_is_cut_into_batches_with_its_channels_first() -> None:
    programmes = "".join(
        f'<programme start="2026112620{i}000 +0100" stop="2026112620{i}500 +0100" channel="TF1.fr">'
        f"<title>P{i}</title></programme>"
        for i in range(5)
    )
    xml = f'<tv><channel id="TF1.fr"><display-name>TF1</display-name></channel>{programmes}</tv>'

    batches = _batches(xml, _france(), batch_size=2)

    assert [len(batch.broadcasts) for batch in batches] == [2, 2, 1]
    assert [len(batch.channels) for batch in batches] == [1, 0, 0]


@pytest.mark.parametrize(
    ("payload", "reason"),
    [
        (
            gzip.compress(b'<?xml version="1.0"?><!DOCTYPE tv [<!ENTITY a "aaaa">]><tv>&a;</tv>'),
            "forbidden_markup",
        ),
        (gzip.compress(b"<tv><channel id='a'>")[:-8], "truncated"),
        (gzip.compress(b"<tv><channel></tv>"), "malformed"),
    ],
)
def test_a_guide_that_cannot_be_read_whole_is_refused_with_its_reason(
    payload: bytes, reason: str
) -> None:
    with pytest.raises(XmltvReadError) as refused:
        list(parse_batches(payload, _france(), zone=PARIS, now=NOW, batch_size=10))
    assert refused.value.reason == reason


def test_a_compression_bomb_stops_at_the_ceiling_not_at_the_end() -> None:
    small = replace(_france(), max_decompressed_bytes=1024)
    bomb = gzip.compress(b"<tv>" + b" " * 10_000_000 + b"</tv>")

    with pytest.raises(XmltvReadError) as refused:
        list(parse_batches(bomb, small, zone=PARIS, now=NOW, batch_size=10))
    assert refused.value.reason == "too_large"


def test_a_plain_xml_guide_is_read_like_an_archive() -> None:
    data = _GUIDE.encode("utf-8")
    (batch,) = list(parse_batches(data, _france(), zone=PARIS, now=NOW, batch_size=100))
    assert len(batch.broadcasts) == 2


@pytest.mark.parametrize(
    ("raw", "policy", "expected"),
    [
        (
            "20261126201000 +0100",
            TimestampPolicy.DECLARED,
            datetime(2026, 11, 26, 19, 10, tzinfo=UTC),
        ),
        (
            "20261126201000 -0500",
            TimestampPolicy.DECLARED,
            datetime(2026, 11, 27, 1, 10, tzinfo=UTC),
        ),
        ("20261126201000", TimestampPolicy.DECLARED, datetime(2026, 11, 26, 20, 10, tzinfo=UTC)),
        ("202611262010", TimestampPolicy.DECLARED, datetime(2026, 11, 26, 20, 10, tzinfo=UTC)),
        (
            "20261126190000 +0000",
            TimestampPolicy.NAIVE_LOCAL,
            datetime(2026, 11, 26, 11, 0, tzinfo=UTC),
        ),
        ("not a time", TimestampPolicy.DECLARED, None),
        ("20261399250000 +0100", TimestampPolicy.DECLARED, None),
        (None, TimestampPolicy.DECLARED, None),
    ],
)
def test_an_instant_is_read_under_its_source_policy(
    raw: str | None, policy: TimestampPolicy, expected: datetime | None
) -> None:
    assert read_instant(raw, policy, SHANGHAI) == expected


@pytest.mark.parametrize(
    ("value", "age"),
    [
        ("-12", 12),
        ("-10", 10),
        ("Tout public", 0),
        ("FSK 16", 16),
        ("TV-14", 14),
        ("TV-MA", 17),
        ("TV-Y7", 7),
        ("PG-13", 13),
        ("12A", 12),
        ("TV-PG", None),
        ("99", None),
        ("", None),
        (None, None),
    ],
)
def test_a_rating_states_an_age_only_when_its_value_says_one(
    value: str | None, age: int | None
) -> None:
    assert rating_age(value) == age


def test_episode_numbers_read_both_xmltv_numberings() -> None:
    assert episode_numbers("1.4.0/1", None) == (2, 5)
    assert episode_numbers(".4.", None) == (None, 5)
    assert episode_numbers(None, "S02E05") == (2, 5)
    assert episode_numbers(None, "Épisode 5") == (None, None)
    assert episode_numbers("..", None) == (None, None)


def test_an_image_is_kept_only_on_a_declared_host_over_https() -> None:
    hosts = frozenset({"cdn.example"})
    assert image_url("http://cdn.example/a.jpg?w=3", hosts, 200) == "https://cdn.example/a.jpg?w=3"
    assert image_url("https://other.example/a.jpg", hosts, 200) is None
    assert image_url("https://user:pw@cdn.example/a.jpg", hosts, 200) is None
    assert image_url("https://cdn.example:8443/a.jpg", hosts, 200) is None
    assert image_url("ftp://cdn.example/a.jpg", hosts, 200) is None
    assert image_url("https://cdn.example/" + "a" * 300, hosts, 200) is None


def test_a_production_year_must_be_plausible() -> None:
    assert production_year("2024", now=NOW) == 2024
    assert production_year("20240115", now=NOW) == 2024
    assert production_year("2031", now=NOW) is None
    assert production_year("abcd", now=NOW) is None
