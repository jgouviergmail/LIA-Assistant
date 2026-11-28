"""Localized vocabulary of the Media section's chat cards (lot F, 2026-11-27).

The words are the Media page's own (``media.*`` in the six web locales): a broadcast
or a film reads the same in a chat answer and on the page. Placeholders are filled
by :func:`media_card_label` through ``str.format``.
"""

from typing import Final, Literal

from src.core.i18n import resolve_language
from src.core.i18n_types import Language, canonical_language

MediaCardLabel = Literal[
    "broadcast_new",
    "broadcast_rerun",
    "broadcast_subtitles",
    "broadcast_audio_described",
    "broadcast_age",
    "season_episode",
    "episode",
    "broadcast_film_rating",
    "credit_director",
    "credit_actor",
    "credit_presenter",
    "credit_guest",
    "credit_writer",
    "credit_producer",
    "film_release",
    "film_release_limited",
    "film_directors",
    "film_producers",
    "film_cast",
    "film_trailer",
    "film_original_title",
    "film_rating",
    "film_votes_one",
    "film_votes_other",
    "film_no_rating",
    "film_certification",
    "broadcast_following",
    "broadcast_source",
    "film_teaser",
    "duration_hours_minutes",
    "duration_hours",
    "duration_minutes",
    "film_on_tv",
    "film_airing",
    "film_airings_more_one",
    "film_airings_more_other",
    "genre_movie",
    "genre_tv_movie",
    "genre_series",
    "genre_documentary",
    "genre_news",
    "genre_sport",
    "genre_kids",
    "genre_entertainment",
    "genre_magazine",
    "genre_music",
    "genre_reality",
    "genre_culture",
    "genre_adult",
    "film_overview_language",
    "film_overview_other_language",
]

_LABELS: Final[dict[MediaCardLabel, dict[Language, str]]] = {
    "broadcast_new": {
        "en": "New",
        "fr": "Inédit",
        "de": "Erstausstrahlung",
        "es": "Estreno",
        "it": "Inedito",
        "zh-CN": "首播",
    },
    "broadcast_rerun": {
        "en": "Rerun",
        "fr": "Rediffusion",
        "de": "Wiederholung",
        "es": "Reposición",
        "it": "Replica",
        "zh-CN": "重播",
    },
    "broadcast_subtitles": {
        "en": "Subtitled",
        "fr": "Sous-titré",
        "de": "Untertitelt",
        "es": "Subtitulado",
        "it": "Sottotitolato",
        "zh-CN": "有字幕",
    },
    "broadcast_audio_described": {
        "en": "Audio described",
        "fr": "Audiodescription",
        "de": "Audiodeskription",
        "es": "Audiodescripción",
        "it": "Audiodescrizione",
        "zh-CN": "口述影像",
    },
    "broadcast_age": {
        "en": "Not for under {age}s",
        "fr": "Déconseillé aux moins de {age} ans",
        "de": "Nicht unter {age} Jahren",
        "es": "No recomendado para menores de {age} años",
        "it": "Sconsigliato ai minori di {age} anni",
        "zh-CN": "{age} 岁以下不宜观看",
    },
    "season_episode": {
        "en": "Season {season}, episode {episode}",
        "fr": "Saison {season}, épisode {episode}",
        "de": "Staffel {season}, Folge {episode}",
        "es": "Temporada {season}, episodio {episode}",
        "it": "Stagione {season}, episodio {episode}",
        "zh-CN": "第 {season} 季第 {episode} 集",
    },
    "episode": {
        "en": "Episode {episode}",
        "fr": "Épisode {episode}",
        "de": "Folge {episode}",
        "es": "Episodio {episode}",
        "it": "Episodio {episode}",
        "zh-CN": "第 {episode} 集",
    },
    "broadcast_film_rating": {
        "en": "{rating}/10 on TMDB",
        "fr": "{rating}/10 sur TMDB",
        "de": "{rating}/10 auf TMDB",
        "es": "{rating}/10 en TMDB",
        "it": "{rating}/10 su TMDB",
        "zh-CN": "TMDB 评分 {rating}/10",
    },
    "credit_director": {
        "en": "Director",
        "fr": "Réalisation",
        "de": "Regie",
        "es": "Dirección",
        "it": "Regia",
        "zh-CN": "导演",
    },
    "credit_actor": {
        "en": "With",
        "fr": "Avec",
        "de": "Mit",
        "es": "Con",
        "it": "Con",
        "zh-CN": "主演",
    },
    "credit_presenter": {
        "en": "Presented by",
        "fr": "Présentation",
        "de": "Moderation",
        "es": "Presentado por",
        "it": "Conduzione",
        "zh-CN": "主持",
    },
    "credit_guest": {
        "en": "Guests",
        "fr": "Invités",
        "de": "Gäste",
        "es": "Invitados",
        "it": "Ospiti",
        "zh-CN": "嘉宾",
    },
    "credit_writer": {
        "en": "Writer",
        "fr": "Scénario",
        "de": "Drehbuch",
        "es": "Guion",
        "it": "Sceneggiatura",
        "zh-CN": "编剧",
    },
    "credit_producer": {
        "en": "Producer",
        "fr": "Production",
        "de": "Produktion",
        "es": "Producción",
        "it": "Produzione",
        "zh-CN": "制片",
    },
    "film_release": {
        "en": "Out on {date}",
        "fr": "Sortie le {date}",
        "de": "Kinostart am {date}",
        "es": "Estreno el {date}",
        "it": "Uscita il {date}",
        "zh-CN": "{date} 上映",
    },
    "film_release_limited": {
        "en": "Limited release on {date}",
        "fr": "Sortie limitée le {date}",
        "de": "Begrenzter Kinostart am {date}",
        "es": "Estreno limitado el {date}",
        "it": "Uscita limitata il {date}",
        "zh-CN": "{date} 限量上映",
    },
    "film_directors": {
        "en": "Directed by",
        "fr": "Réalisation",
        "de": "Regie",
        "es": "Dirección",
        "it": "Regia",
        "zh-CN": "导演",
    },
    "film_producers": {
        "en": "Produced by",
        "fr": "Production",
        "de": "Produktion",
        "es": "Producción",
        "it": "Produzione",
        "zh-CN": "制片",
    },
    "film_cast": {
        "en": "Cast",
        "fr": "Distribution",
        "de": "Besetzung",
        "es": "Reparto",
        "it": "Cast",
        "zh-CN": "演员",
    },
    "film_trailer": {
        "en": "Watch the trailer",
        "fr": "Voir la bande-annonce",
        "de": "Trailer ansehen",
        "es": "Ver el tráiler",
        "it": "Guarda il trailer",
        "zh-CN": "观看预告片",
    },
    "film_original_title": {
        "en": "Original title: {title}",
        "fr": "Titre original : {title}",
        "de": "Originaltitel: {title}",
        "es": "Título original: {title}",
        "it": "Titolo originale: {title}",
        "zh-CN": "原名：{title}",
    },
    "film_rating": {
        "en": "{rating}/10",
        "fr": "{rating}/10",
        "de": "{rating}/10",
        "es": "{rating}/10",
        "it": "{rating}/10",
        "zh-CN": "{rating}/10",
    },
    "film_votes_one": {
        "en": "{formatted} vote",
        "fr": "{formatted} vote",
        "de": "{formatted} Stimme",
        "es": "{formatted} voto",
        "it": "{formatted} voto",
        "zh-CN": "{formatted} 票",
    },
    "film_votes_other": {
        "en": "{formatted} votes",
        "fr": "{formatted} votes",
        "de": "{formatted} Stimmen",
        "es": "{formatted} votos",
        "it": "{formatted} voti",
        "zh-CN": "{formatted} 票",
    },
    "film_no_rating": {
        "en": "Not rated yet",
        "fr": "Pas encore noté",
        "de": "Noch nicht bewertet",
        "es": "Aún sin valorar",
        "it": "Non ancora votato",
        "zh-CN": "暂无评分",
    },
    "film_certification": {
        "en": "Rated {value}",
        "fr": "Classification : {value}",
        "de": "Freigabe: {value}",
        "es": "Clasificación: {value}",
        "it": "Classificazione: {value}",
        "zh-CN": "分级：{value}",
    },
    "broadcast_following": {
        "en": "Then at {time}: {title}",
        "fr": "Ensuite à {time} : {title}",
        "de": "Danach um {time}: {title}",
        "es": "Después a las {time}: {title}",
        "it": "Poi alle {time}: {title}",
        "zh-CN": "{time} 接着播出：{title}",
    },
    "broadcast_source": {
        "en": "Guide published by {name}",
        "fr": "Programme publié par {name}",
        "de": "Programm veröffentlicht von {name}",
        "es": "Programación publicada por {name}",
        "it": "Guida pubblicata da {name}",
        "zh-CN": "节目单由 {name} 发布",
    },
    "film_teaser": {
        "en": "Watch the teaser",
        "fr": "Voir le teaser",
        "de": "Teaser ansehen",
        "es": "Ver el teaser",
        "it": "Guarda il teaser",
        "zh-CN": "观看先导预告",
    },
    "duration_hours_minutes": {
        "en": "{hours} h {minutes} min",
        "fr": "{hours} h {minutes}",
        "de": "{hours} Std. {minutes}",
        "es": "{hours} h {minutes}",
        "it": "{hours} h {minutes}",
        "zh-CN": "{hours} 小时 {minutes} 分",
    },
    "duration_hours": {
        "en": "{hours} h",
        "fr": "{hours} h",
        "de": "{hours} Std.",
        "es": "{hours} h",
        "it": "{hours} h",
        "zh-CN": "{hours} 小时",
    },
    "duration_minutes": {
        "en": "{minutes} min",
        "fr": "{minutes} min",
        "de": "{minutes} Min.",
        "es": "{minutes} min",
        "it": "{minutes} min",
        "zh-CN": "{minutes} 分钟",
    },
    "film_on_tv": {
        "en": "On TV",
        "fr": "À la télé",
        "de": "Im Fernsehen",
        "es": "En televisión",
        "it": "In TV",
        "zh-CN": "电视播出",
    },
    "film_airing": {
        "en": "{channel}, {day} at {time}",
        "fr": "{channel}, {day} à {time}",
        "de": "{channel}, {day} um {time}",
        "es": "{channel}, {day} a las {time}",
        "it": "{channel}, {day} alle {time}",
        "zh-CN": "{channel}，{day} {time}",
    },
    "film_airings_more_one": {
        "en": "and {count} more broadcast",
        "fr": "et {count} autre diffusion",
        "de": "und {count} weitere Ausstrahlung",
        "es": "y {count} emisión más",
        "it": "e {count} altra messa in onda",
        "zh-CN": "另有 {count} 次播出",
    },
    "film_airings_more_other": {
        "en": "and {count} more broadcasts",
        "fr": "et {count} autres diffusions",
        "de": "und {count} weitere Ausstrahlungen",
        "es": "y {count} emisiones más",
        "it": "e altre {count} messe in onda",
        "zh-CN": "另有 {count} 次播出",
    },
    "genre_movie": {
        "en": "Film",
        "fr": "Film",
        "de": "Spielfilm",
        "es": "Película",
        "it": "Film",
        "zh-CN": "电影",
    },
    "genre_tv_movie": {
        "en": "TV film",
        "fr": "Téléfilm",
        "de": "Fernsehfilm",
        "es": "Telefilme",
        "it": "Film TV",
        "zh-CN": "电视电影",
    },
    "genre_series": {
        "en": "Series",
        "fr": "Série",
        "de": "Serie",
        "es": "Serie",
        "it": "Serie",
        "zh-CN": "剧集",
    },
    "genre_documentary": {
        "en": "Documentary",
        "fr": "Documentaire",
        "de": "Dokumentation",
        "es": "Documental",
        "it": "Documentario",
        "zh-CN": "纪录片",
    },
    "genre_news": {
        "en": "News",
        "fr": "Information",
        "de": "Nachrichten",
        "es": "Informativo",
        "it": "Informazione",
        "zh-CN": "新闻",
    },
    "genre_sport": {
        "en": "Sport",
        "fr": "Sport",
        "de": "Sport",
        "es": "Deportes",
        "it": "Sport",
        "zh-CN": "体育",
    },
    "genre_kids": {
        "en": "Kids",
        "fr": "Jeunesse",
        "de": "Kinder",
        "es": "Infantil",
        "it": "Bambini",
        "zh-CN": "少儿",
    },
    "genre_entertainment": {
        "en": "Entertainment",
        "fr": "Divertissement",
        "de": "Unterhaltung",
        "es": "Entretenimiento",
        "it": "Intrattenimento",
        "zh-CN": "综艺",
    },
    "genre_magazine": {
        "en": "Magazine",
        "fr": "Magazine",
        "de": "Magazin",
        "es": "Magacín",
        "it": "Rotocalco",
        "zh-CN": "专题节目",
    },
    "genre_music": {
        "en": "Music",
        "fr": "Musique",
        "de": "Musik",
        "es": "Música",
        "it": "Musica",
        "zh-CN": "音乐",
    },
    "genre_reality": {
        "en": "Reality TV",
        "fr": "Téléréalité",
        "de": "Reality-TV",
        "es": "Telerrealidad",
        "it": "Reality",
        "zh-CN": "真人秀",
    },
    "genre_culture": {
        "en": "Culture",
        "fr": "Culture",
        "de": "Kultur",
        "es": "Cultura",
        "it": "Cultura",
        "zh-CN": "文化",
    },
    "genre_adult": {
        "en": "Adult",
        "fr": "Adulte",
        "de": "Erwachsene",
        "es": "Adultos",
        "it": "Adulti",
        "zh-CN": "成人",
    },
    "film_overview_language": {
        "en": "Synopsis only available in {language}",
        "fr": "Synopsis disponible seulement en {language}",
        "de": "Inhaltsangabe nur auf {language} verfügbar",
        "es": "Sinopsis disponible solo en {language}",
        "it": "Sinossi disponibile solo in {language}",
        "zh-CN": "剧情简介仅有{language}版本",
    },
    "film_overview_other_language": {
        "en": "Synopsis only available in another language",
        "fr": "Synopsis disponible seulement dans une autre langue",
        "de": "Inhaltsangabe nur in einer anderen Sprache verfügbar",
        "es": "Sinopsis disponible solo en otro idioma",
        "it": "Sinossi disponibile solo in un'altra lingua",
        "zh-CN": "剧情简介仅有其他语言版本",
    },
}

#: The six languages' names in each reader's language, as the page names them
#: (`Intl.DisplayNames`, CLDR), each keyed by the canonical codes: what a synopsis's language
#: reads as.
_LANGUAGE_NAMES_IN: Final[dict[Language, dict[str, str]]] = {
    "en": {
        "en": "English",
        "fr": "French",
        "de": "German",
        "es": "Spanish",
        "it": "Italian",
        "zh-CN": "Chinese",
    },
    "fr": {
        "en": "anglais",
        "fr": "français",
        "de": "allemand",
        "es": "espagnol",
        "it": "italien",
        "zh-CN": "chinois",
    },
    "de": {
        "en": "Englisch",
        "fr": "Französisch",
        "de": "Deutsch",
        "es": "Spanisch",
        "it": "Italienisch",
        "zh-CN": "Chinesisch",
    },
    "es": {
        "en": "inglés",
        "fr": "francés",
        "de": "alemán",
        "es": "español",
        "it": "italiano",
        "zh-CN": "chino",
    },
    "it": {
        "en": "inglese",
        "fr": "francese",
        "de": "tedesco",
        "es": "spagnolo",
        "it": "italiano",
        "zh-CN": "cinese",
    },
    "zh-CN": {
        "en": "英语",
        "fr": "法语",
        "de": "德语",
        "es": "西班牙语",
        "it": "意大利语",
        "zh-CN": "中文",
    },
}


def media_card_label(key: MediaCardLabel, language: str, /, **values: object) -> str:
    """A Media card's words in the reader's language, its placeholders filled.

    Args:
        key: The label.
        language: The reader's language (any spelling; resolved once). Positional, so that a
            label may name a ``{language}`` of its own among its placeholders.
        **values: The placeholders the label names (``season``, ``date``…).

    Returns:
        The label, ready to be escaped by the card that draws it.
    """
    text = _LABELS[key][resolve_language(language)]
    return text.format(**values) if values else text


def overview_language_note(code: str | None, language: str) -> str | None:
    """What a film card says of a synopsis written in another language than the reader's.

    Args:
        code: The synopsis's language, ISO 639-1 (TMDB's), or ``None`` when unknown.
        language: The reader's language (any spelling).

    Returns:
        The note, naming the language as the page does when it is one of the six; a language
        beyond them is « another language », said rather than named wrongly (the server holds
        no name for it). ``None`` for the reader's own language and for an unknown one.
    """
    if not code or not code.strip():
        return None
    reader = resolve_language(language)
    # The ONE door that tells a language beyond the six apart (it answers None): never the
    # normaliser, which reads such a language as the default one.
    written = canonical_language(code)
    if written == reader:
        return None
    if written is None:
        return media_card_label("film_overview_other_language", reader)
    return media_card_label(
        "film_overview_language", reader, language=_LANGUAGE_NAMES_IN[reader][written]
    )
