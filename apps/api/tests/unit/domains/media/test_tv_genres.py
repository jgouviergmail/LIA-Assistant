"""A broadcast's genre is declared by its guide's labels, measured on six real guides (2026-11-26).

Every case below is a label combination read in a qualified guide, with the genre
a person filtering the guide expects. Measured coverage of the rules on the whole
files: « other » is 7 % of the French TNT guide and 9 % of the German one, the rest
of the British and US « other » being teleshopping and religious channels.
"""

from __future__ import annotations

import pytest

from src.domains.media.tv_genres import TvGenre, genre_for, is_new_label

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("categories", "episodic", "expected"),
    [
        # France (xmltvfr.fr): one label, the specific word inside it decides.
        (["Série d'animation"], True, TvGenre.KIDS),
        (["Magazine d'information"], False, TvGenre.NEWS),
        (["Magazine sportif"], False, TvGenre.SPORT),
        (["Documentaire de société"], False, TvGenre.DOCUMENTARY),
        (["Téléfilm mélodramatique"], False, TvGenre.TV_MOVIE),
        (["Téléréalité"], True, TvGenre.REALITY),
        (["Série humoristique"], True, TvGenre.SERIES),
        (["Série"], True, TvGenre.SERIES),
        (["Jeu"], False, TvGenre.ENTERTAINMENT),
        (["Clips"], False, TvGenre.MUSIC),
        (["Cinéma"], False, TvGenre.MOVIE),
        (["Court-métrage"], False, TvGenre.MOVIE),
        (["Doc Histoire"], False, TvGenre.DOCUMENTARY),
        (["Météo"], False, TvGenre.NEWS),
        (["Autre"], False, TvGenre.OTHER),
        (["Programme indéterminé"], False, TvGenre.OTHER),
        # A film-genre word alone: a series when it is an episode, a film otherwise.
        (["Drame"], False, TvGenre.MOVIE),
        (["Comédie"], True, TvGenre.SERIES),
        # Germany (epgshare01): compounds and foreign labels inside one guide.
        (["Krimiserie"], True, TvGenre.SERIES),
        (["Zeichentrickserie"], True, TvGenre.KIDS),
        (["Dokusoap"], True, TvGenre.REALITY),
        (["Spielfilm"], False, TvGenre.MOVIE),
        (["Wetterbericht"], False, TvGenre.NEWS),
        (["Regionalinfos"], False, TvGenre.NEWS),
        (["Formel 1"], False, TvGenre.SPORT),
        (["Komödie"], False, TvGenre.MOVIE),
        (["Special", "Entertainment"], False, TvGenre.ENTERTAINMENT),
        # Britain: broad bucket first, the specific label after it decides.
        (["News & Documentary", "News"], False, TvGenre.NEWS),
        (["News & Documentary", "Nature"], False, TvGenre.DOCUMENTARY),
        (["Entertainment", "Drama"], True, TvGenre.SERIES),
        (["Entertainment", "Game Show"], False, TvGenre.ENTERTAINMENT),
        (["Children", "Under 5"], False, TvGenre.KIDS),
        (["Specialist", "Shopping"], False, TvGenre.OTHER),
        # Italy.
        (["Ragazzi e Musica", "Cartoni Animati"], True, TvGenre.KIDS),
        (["Intrattenimento", "Fiction"], True, TvGenre.SERIES),
        (["Informazione", "Sport"], False, TvGenre.SPORT),
        (["Mondo e Tendenze", "Documentario"], False, TvGenre.DOCUMENTARY),
        (["Soap opera"], True, TvGenre.SERIES),
        # United States: a bare « Series » only marks an episodic programme.
        (["Series", "Animated", "Children"], True, TvGenre.KIDS),
        (["Series", "Talk"], True, TvGenre.ENTERTAINMENT),
        (["Series", "Cooking"], True, TvGenre.MAGAZINE),
        (["Series", "Documentary", "Crime"], True, TvGenre.DOCUMENTARY),
        (["Series", "Adults only", "Erotic"], True, TvGenre.ADULT),
        (["Movie", "Drama"], False, TvGenre.MOVIE),
        (["Series", "Drama"], False, TvGenre.SERIES),
        (["Children", "Educational"], False, TvGenre.KIDS),
        # Nothing said.
        ([], False, TvGenre.OTHER),
    ],
)
def test_a_guide_label_combination_reads_as_the_genre_a_person_expects(
    categories: list[str], episodic: bool, expected: TvGenre
) -> None:
    assert genre_for(categories, episodic=episodic) is expected


def test_a_word_only_matches_at_a_word_start_where_its_stem_says_so() -> None:
    # « jeu » is a game show, « déjeuner » is not; « art » is not « cartoni » / « start ».
    assert genre_for(["Déjeuner sur l'herbe"], episodic=False) is not TvGenre.ENTERTAINMENT
    assert genre_for(["Start-up"], episodic=False) is TvGenre.OTHER
    # « science-fiction » is a film genre, not a science documentary.
    assert genre_for(["Science-fiction"], episodic=False) is TvGenre.MOVIE
    assert genre_for(["Science"], episodic=False) is TvGenre.DOCUMENTARY


def test_a_new_mark_is_not_a_genre() -> None:
    assert is_new_label("Inédit")
    assert is_new_label("INEDIT")
    assert not is_new_label("Série")
    assert genre_for(["Inédit"], episodic=False) is TvGenre.OTHER
    assert genre_for(["Inédit", "Série"], episodic=True) is TvGenre.SERIES


@pytest.mark.parametrize(
    ("categories", "episodic", "expected"),
    [
        (["Fantascienza"], False, TvGenre.MOVIE),
        (["Serie TV", "Fantascienza"], True, TvGenre.SERIES),
        (["Science fiction"], False, TvGenre.MOVIE),
        (["Series", "Science Fiction"], True, TvGenre.SERIES),
        (["Série de science-fiction"], True, TvGenre.SERIES),
        (["Sci-Fi-Serie"], True, TvGenre.SERIES),
        (["Documentaire scientifique"], False, TvGenre.DOCUMENTARY),
    ],
)
def test_science_fiction_is_a_film_genre_never_a_science_documentary(
    categories: list[str], episodic: bool, expected: TvGenre
) -> None:
    assert genre_for(categories, episodic=episodic) is expected
