"""The design's temporal experiment runs against the actual immutable product models."""

from datetime import UTC, datetime, timedelta
from itertools import product

import pytest

from src.core.constants import MEDIA_TMDB_LIST_TTL_SECONDS
from src.domains.media.stream_models import (
    Availability,
    Observation,
    StreamSnapshot,
    StreamWork,
    WatchOffer,
)
from src.domains.media.works import WorkRef

pytestmark = pytest.mark.unit
TTL = MEDIA_TMDB_LIST_TTL_SECONDS


@pytest.mark.parametrize(
    "base,age,delay,empty",
    list(
        product(
            (0, 100000, 1796079600), (0, 1, TTL - 1, TTL, TTL + 1), (0, 1, 59, TTL), (False, True)
        )
    ),
)
def test_original_deadline_survives_republication_and_json(
    base: int, age: int, delay: int, empty: bool
) -> None:
    observed = datetime.fromtimestamp(base, UTC)
    published = observed + timedelta(seconds=age)
    now = published + timedelta(seconds=delay)
    ref = WorkRef(kind="tv", tmdb_id=1)
    offer = Availability(
        ref=ref,
        country="FR",
        observed_at=observed,
        expires_at=observed + timedelta(seconds=TTL),
        offers=() if empty else (WatchOffer(provider_id=8, monetization="flatrate"),),
    )
    discovery = Observation(observed_at=published, expires_at=published + timedelta(seconds=TTL))
    snapshot = StreamSnapshot(
        generation="epoch:1",
        country="FR",
        language="fr",
        published_at=published,
        works=() if empty else (StreamWork(ref=ref, title="A", availability=offer),),
        dependencies=(discovery, offer) if empty else (discovery,),
    )
    copied = StreamSnapshot.model_validate_json(snapshot.model_dump_json())
    assert copied.fresh_until == offer.expires_at
    assert copied.is_fresh(now) == (age + delay < TTL)
