"""The TV guide sources, declared per country (owner decision Q1, 2026-11-26).

A guide is a third-party XMLTV file. Each entry below was QUALIFIED before it
was declared: the raw ``start`` of fixed-time news was compared with the real
hour (TF1 « JT 20h », Das Erste « Tagesschau », BBC One news, « Telediario »,
« Tg1 », CCTV « 新闻联播 », 2026-11-26), and its fields were measured
(docs/superpowers/plans/2026-11-26-media-section-plan.md, lot 0). A source is
never inferred from a URL: what its times mean is DECLARED here.

- ``DECLARED``: the file's offsets are true (xmltvfr.fr, epgshare01).
- ``NAIVE_LOCAL``: the file writes local wall time and a wrong offset; its
  times are read in the country's zone (epg.pw labels China time ``+0000``).
  epg.pw is used only where nothing better was found (owner decision Q1): its
  French, British and German files are 7 to 8 hours off and carry no category.

An operator replaces a declared address with ``MEDIA_TV_SOURCE_URLS``; the
replacement keeps the source's declared policy, hosts and bounds, and a country
the registry does not declare refuses the boot.

The image hosts are the hosts measured in each file (programmes and channel
logos); a host serving the whole internet (a bare cloud bucket) is not one.
Every declared host answered ``https`` on 2026-11-26, so an ``http`` reference
is read over ``https``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from enum import StrEnum
from types import MappingProxyType
from typing import Final

from src.core.config import settings
from src.core.config.media import parse_tv_source_overrides
from src.core.constants import (
    MEDIA_TV_MAX_COMPRESSED_BYTES_DEFAULT,
    MEDIA_TV_MAX_DECOMPRESSED_BYTES_DEFAULT,
)
from src.core.i18n_types import Language
from src.domains.media.countries import MEDIA_COUNTRIES
from src.infrastructure.startup.errors import StartupCompletenessError


class TimestampPolicy(StrEnum):
    """What a guide's ``start``/``stop`` offsets mean."""

    DECLARED = "declared"
    NAIVE_LOCAL = "naive_local"


@dataclass(frozen=True, slots=True)
class TvSource:
    """One qualified guide.

    Attributes:
        country: The country it serves (a ``MEDIA_COUNTRIES`` key).
        url: The archive's address (gzip or plain XMLTV).
        language: The language its text is written in (genre rules).
        timestamp_policy: What its offsets mean.
        attribution_name: The name shown beside the guide.
        attribution_url: Where that name links to.
        production_dates: Whether ``<date>`` is a production year (epg.pw
            writes the AIRING day there).
        main_channel_ids: The country's main channels, in rank order; empty
            means every channel of the file is a main channel, in file order.
        image_hosts: The hosts an image or a logo may come from.
        max_compressed_bytes: Download ceiling.
        max_decompressed_bytes: Ceiling of the XML read out of the archive.
    """

    country: str
    url: str
    language: Language
    timestamp_policy: TimestampPolicy
    attribution_name: str
    attribution_url: str
    production_dates: bool
    main_channel_ids: tuple[str, ...]
    image_hosts: frozenset[str]
    max_compressed_bytes: int = MEDIA_TV_MAX_COMPRESSED_BYTES_DEFAULT
    max_decompressed_bytes: int = MEDIA_TV_MAX_DECOMPRESSED_BYTES_DEFAULT


_XMLTVFR = ("XMLTV Fr", "https://xmltvfr.fr/")
_EPGSHARE = ("epgshare01", "https://epgshare01.online/")
_EPG_PW = ("EPG.PW", "https://epg.pw/")
_EPGSHARE_BASE = "https://epgshare01.online/epgshare01/epg_ripper_"

_DECLARED_SOURCES: Final[Mapping[str, TvSource]] = MappingProxyType(
    {
        "FR": TvSource(
            "FR",
            "https://xmltvfr.fr/xmltv/xmltv_tnt.xml.gz",
            "fr",
            TimestampPolicy.DECLARED,
            *_XMLTVFR,
            production_dates=True,
            # The TNT file IS the main set, in channel-number order.
            main_channel_ids=(),
            image_hosts=frozenset(
                {
                    "static-cdn.tv.sfr.net",
                    "images.voomotion.be",
                    "www.programme-tv.net",
                    "tv7j.cdnartwhere.eu",
                    "tv.cdnartwhere.eu",
                }
            ),
        ),
        "GB": TvSource(
            "GB",
            f"{_EPGSHARE_BASE}UK1.xml.gz",
            "en",
            TimestampPolicy.DECLARED,
            *_EPGSHARE,
            production_dates=True,
            main_channel_ids=(
                "BBC.One.EastHD.uk",
                "BBC.Two.HD.uk",
                "ITV1.HD.uk",
                "Channel.4.HD.uk",
                "Channel.5.HD.uk",
                "BBC.Three.HD.uk",
                "BBC.Four.HD.uk",
                "ITV2.HD.uk",
                "E4.HD.uk",
                "Sky.One.HD.uk",
            ),
            image_hosts=frozenset(
                {
                    "images.metadata.sky.com",
                    "tv.assets.pressassociation.io",
                    "jrsy.tmsimg.com",
                    "d2n0069hmnqmmx.cloudfront.net",
                    "cdn.tv-guide.future.sensi.link",
                    "assets.tv24.co",
                }
            ),
        ),
        "DE": TvSource(
            "DE",
            f"{_EPGSHARE_BASE}DE1.xml.gz",
            "de",
            TimestampPolicy.DECLARED,
            *_EPGSHARE,
            production_dates=True,
            main_channel_ids=(
                "Das.Erste.de",
                "ZDF.de",
                "RTL.de",
                "SAT.1.de",
                "ProSieben.de",
                "VOX.de",
                "kabel.eins.de",
                "RTLZWEI.de",
                "ARTE.de",
                "3sat.de",
                "ZDFneo.de",
            ),
            image_hosts=frozenset(
                {
                    "img.tvspielfilm.de",
                    "dtil.tmsimg.com",
                    "epg-image.hoerzu.de",
                    "ngiss.t-online.de",
                    "sender.epglogos.de",
                    "cfres-71f3.kxcdn.com",
                }
            ),
        ),
        "ES": TvSource(
            "ES",
            f"{_EPGSHARE_BASE}ES1.xml.gz",
            "es",
            TimestampPolicy.DECLARED,
            *_EPGSHARE,
            production_dates=True,
            main_channel_ids=(
                "La.1.es",
                "La.2.es",
                "Antena.3.es",
                "Cuatro.es",
                "Telecinco.es",
                "laSexta.es",
                "Teledeporte.es",
                "Neox.es",
                "Nova.es",
                "Mega.es",
                "Atreseries.es",
                "Energy.es",
                "Divinity.es",
                "Boing.es",
                "DMAX.es",
                "Paramount.Network.es",
                "TRECE.es",
            ),
            image_hosts=frozenset({"cdn.sincroguia.tv"}),
        ),
        "IT": TvSource(
            "IT",
            f"{_EPGSHARE_BASE}IT1.xml.gz",
            "it",
            TimestampPolicy.DECLARED,
            *_EPGSHARE,
            production_dates=True,
            main_channel_ids=(
                "Rai1.it",
                "Rai2.it",
                "Rai3.it",
                "Rete.4.it",
                "Canale.5.it",
                "Italia.1.it",
                "LA7.HD.it",
                "TV8.HD.it",
                "Nove.it",
                "cielo.it",
                "Iris.it",
                "DMAX.it",
                "Real.Time.it",
            ),
            image_hosts=frozenset(
                {
                    "guidatv.sky.it",
                    "www.raiplay.it",
                    "static2.mediasetplay.mediaset.it",
                    "staticqbr-prod-ch.gnp.cloud.sunrisetv.ch",
                    "staticqbr-ch-prod.prod.cdn.dmdsdp.com",
                }
            ),
        ),
        "US": TvSource(
            "US",
            f"{_EPGSHARE_BASE}US2.xml.gz",
            "en",
            TimestampPolicy.DECLARED,
            *_EPGSHARE,
            production_dates=True,
            main_channel_ids=(
                "NBC.East.Stream.us2",
                "CW.us2",
                "PBS.Stream.us2",
                "CNN.HD.us2",
                "ESPN.HD.us2",
                "HBO.East.us2",
                "AMC.HD.us2",
                "FX.HD.us2",
                "TNT.HD.us2",
                "USA.Network.HD.us2",
            ),
            image_hosts=frozenset(
                {"dtil.tmsimg.com", "cdn.tvpassport.com", "image.xumo.com", "p-img.movetv.com"}
            ),
        ),
        "CN": TvSource(
            "CN",
            "https://epg.pw/xmltv/epg_CN.xml.gz",
            "zh-CN",
            TimestampPolicy.NAIVE_LOCAL,
            *_EPG_PW,
            # epg.pw writes the airing day in <date>, not a production year.
            production_dates=False,
            # The file lists each big channel up to four times; the richest id is kept.
            main_channel_ids=(
                "545932",
                "545933",
                "545934",
                "545936",
                "545938",
                "545940",
                "545945",
                "545946",
                "545960",
                "545962",
                "545959",
                "545963",
                "545957",
            ),
            image_hosts=frozenset(),
        ),
    }
)


def tv_source(country_code: str) -> TvSource | None:
    """The guide serving ``country_code``, the operator's address applied.

    Args:
        country_code: A country code, any case.

    Returns:
        The source, or ``None`` when no guide is declared for the country.
    """
    code = country_code.strip().upper()
    declared = _DECLARED_SOURCES.get(code)
    if declared is None:
        return None
    override = parse_tv_source_overrides(settings.media_tv_source_urls).get(code)
    return replace(declared, url=override) if override else declared


def declared_countries() -> tuple[str, ...]:
    """Every country a guide is declared for, in declaration order."""
    return tuple(_DECLARED_SOURCES)


def assert_tv_sources_complete() -> None:
    """Refuse to boot on a source the section could not read (ADR-085 pattern).

    Raises:
        StartupCompletenessError: A source serves an undeclared country, an
            address is not https, a ceiling is not positive, or an operator
            override names a country no guide is declared for.
    """
    for code, source in _DECLARED_SOURCES.items():
        if source.country != code or code not in MEDIA_COUNTRIES:
            raise StartupCompletenessError(f"media: guide {code} serves no declared country")
        if not source.url.startswith("https://"):
            raise StartupCompletenessError(f"media: guide {code} is not served over https")
        if min(source.max_compressed_bytes, source.max_decompressed_bytes) <= 0:
            raise StartupCompletenessError(f"media: guide {code} has a non-positive ceiling")
        if len(set(source.main_channel_ids)) != len(source.main_channel_ids):
            raise StartupCompletenessError(f"media: guide {code} ranks a channel twice")
    stray = set(parse_tv_source_overrides(settings.media_tv_source_urls)) - set(_DECLARED_SOURCES)
    if stray:
        raise StartupCompletenessError(
            f"MEDIA_TV_SOURCE_URLS names countries without a declared guide: {sorted(stray)}"
        )
