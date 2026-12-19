"""The automatic mode's four shape questions, as shipped, on their whole corpus.

Nothing is changed: the versioned questions and the production state are asked
several times, so the margins can be read against the distribution AND against how
much an answer moves from one draw to the next. ``current`` is what the prompt files
hold on the day of the run: the rows kept under the wording shipped until 2026-12-15
are filed ``previous``.
"""

from __future__ import annotations

from typing import Any

from scripts.jev_practices.trial import Trial

#: Forty requests written AFTER the first run suggested wider margins, and never used to
#: choose one: (language, request, the condition that sends it to the loop or None).
FRESH: tuple[tuple[str, str, str | None], ...] = (
    ("fr", "Quels sont mes rendez-vous de demain après-midi ?", None),
    ("en", "Read me the last email from my accountant.", None),
    ("es", "¿Qué tareas tengo pendientes para esta semana?", None),
    ("de", "Wie wird das Wetter am Samstag in München?", None),
    ("it", "Crea un promemoria per domani alle 9: chiamare l'idraulico.", None),
    ("zh", "把明天下午三点的会议改到四点。", None),
    ("fr", "Montre-moi mes mails non lus et mes tâches en retard.", None),
    ("en", "What's the phone number of Dr. Evans?", None),
    ("es", "Envía un correo a Marta Ruiz para confirmar la reunión del jueves.", None),
    ("de", "Zeig mir meine Termine von nächster Woche.", None),
    ("it", "Quanto fa il 18 % di 250 euro?", None),
    ("zh", "我的提醒事项有哪些?", None),
    ("fr", "Que sais-tu de mon frère Paul ?", None),
    ("en", "What do you know about my colleague Sarah?", None),
    ("es", "Busca restaurantes italianos cerca de casa.", None),
    ("de", "Welche Dateien habe ich diese Woche in meinem Drive geändert?", None),
    ("it", "Qual è l'indirizzo della riunione di domani?", None),
    ("zh", "谁发来了关于发票的那封邮件?", None),
    ("fr", "Résume-moi le dernier mail de la banque.", None),
    ("en", "Add 'buy stamps' to my shopping list.", None),
    ("fr", "Combien d'heures de réunion ai-je au total cette semaine ?", "computed"),
    ("en", "What's the total amount of the invoices I received this month?", "computed"),
    ("es", "¿Cuántos días faltan para mi próxima cita con el dentista?", "computed"),
    ("de", "An welchem Tag habe ich nächste Woche die meisten Termine?", "computed"),
    ("it", "Qual è la durata media delle mie riunioni di questo mese?", "computed"),
    ("zh", "这个月我在超市一共花了多少钱?", "computed"),
    (
        "fr",
        "Vérifie que toutes les réunions de mon agenda de la semaine ont bien une invitation dans mes mails.",
        "cross_check",
    ),
    (
        "en",
        "Do the tasks on my to-do list match the action items in the minutes Laura emailed?",
        "cross_check",
    ),
    (
        "es",
        "Comprueba si las facturas de mi correo coinciden con los pagos anotados en mi hoja de gastos.",
        "cross_check",
    ),
    (
        "de",
        "Stimmen die Geburtstage in meinen Kontakten mit denen in meinem Kalender überein?",
        "cross_check",
    ),
    (
        "it",
        "Controlla se gli allegati citati nelle mail di ieri sono davvero nel mio Drive.",
        "cross_check",
    ),
    ("zh", "帮我准备下周去东京出差需要的一切。", "open_ended"),
    ("fr", "Prépare-moi un brief complet avant ma réunion avec le client Garnier.", "open_ended"),
    ("en", "Help me get organised for moving house next month.", "open_ended"),
    (
        "es",
        "Haz una revisión de cómo he usado mi tiempo este trimestre y dime qué cambiar.",
        "open_ended",
    ),
    (
        "de",
        "Recherchiere alles Wichtige für die Wahl einer neuen Krankenversicherung.",
        "open_ended",
    ),
    (
        "it",
        "Trova il numero della persona che il mio promemoria dice di richiamare.",
        "named_in_text",
    ),
    ("zh", "查一下我待办里提到的那家餐厅的营业时间。", "named_in_text"),
    (
        "fr",
        "Donne-moi l'itinéraire vers l'adresse indiquée dans le mail du notaire.",
        "named_in_text",
    ),
    (
        "en",
        "Look up the contractor my ticket says to hire and tell me about their reviews.",
        "named_in_text",
    ),
)


#: Twelve requests written after a first rewording of the open-ended side was frozen (it
#: came from a corpus, not from real turns, and was replaced: ``mode_limits`` holds the
#: comparison that was kept): six ask what the assistant knows of one named person, place
#: or thing; six ask for a research to carry out.
FRESH_AFTER_REWORDING: tuple[tuple[str, str, str | None], ...] = (
    ("fr", "Que sais-tu sur ma collègue Julie ?", None),
    ("en", "Tell me what you have on record about my landlord.", None),
    ("es", "¿Qué recuerdas de mi viaje a Lisboa?", None),
    ("de", "Was weißt du über meinen Hausarzt?", None),
    ("it", "Cosa sai di mia sorella Marta?", None),
    ("zh", "你对我的老板了解多少?", None),
    (
        "fr",
        "Renseigne-toi à fond sur l'entreprise Garnier avant mon entretien et dis-moi quoi retenir.",
        "open_ended",
    ),
    (
        "en",
        "Find out everything there is to know about solar panel subsidies in my region and what I should do.",
        "open_ended",
    ),
    (
        "es",
        "Investiga a fondo las opciones de colegio para mi hija y prepárame una comparación.",
        "open_ended",
    ),
    (
        "de",
        "Mach eine gründliche Recherche über meinen neuen Arbeitgeber und fass zusammen, was ich wissen muss.",
        "open_ended",
    ),
    (
        "it",
        "Fai un'indagine completa sui fornitori di energia e dimmi quale conviene.",
        "open_ended",
    ),
    ("zh", "帮我全面调查一下这家装修公司,看看值不值得签约。", "open_ended"),
)


async def trials() -> list[Trial]:
    """Every corpus case and every fresh request, with the questions a turn asks."""
    from scripts.agents.execution_mode_corpus import CASES, PROPERTIES
    from src.domains.agents.services.analysis.jev_execution_mode import shape_questions

    specs = {key: question.model_dump() for key, question in shape_questions().items()}

    def shipped(case_id: str, split: str, text: str, gold: dict[str, Any], **meta: str) -> Trial:
        return Trial(
            exp="execution_mode",
            case=case_id,
            split=split,
            variant="current",
            state={"request": text},
            specs=specs,
            gold=gold,
            meta={**meta, "text": text},
        )

    out: list[Trial] = []
    for split, prefix, requests in (
        ("fresh", "fresh", FRESH),
        ("fresh2", "second", FRESH_AFTER_REWORDING),
    ):
        for index, (lang, text, condition) in enumerate(requests):
            gold = {
                **{name: name == condition for name in PROPERTIES},
                "needs_loop": condition is not None,
                "ambiguous": False,
            }
            out.append(
                shipped(
                    f"{prefix}{index:02d}", split, text, gold, lang=lang, shape=condition or "plain"
                )
            )
    for case in CASES:
        gold = {
            **{name: bool(getattr(case, name)) for name in PROPERTIES},
            "needs_loop": case.needs_loop,
            "ambiguous": case.ambiguous,
        }
        out.append(
            shipped(case.case_id, case.split, case.text, gold, lang=case.lang, shape=case.shape)
        )
    return out
