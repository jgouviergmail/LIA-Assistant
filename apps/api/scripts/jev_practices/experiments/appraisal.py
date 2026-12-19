"""Use cases 1 and 3: degree questions asked as Scores.

``appraisal`` — the exchange's appraisal (valence, energy, initiative, quality, the
assistant's own emotion) that the answering model declares about itself today in a
hidden tag after its answer. Eighteen fictional exchanges in six languages, each
labelled only on the dimensions it makes plain; the levels restate the versioned
instruction's own bands.

``passages`` — does a passage answer a question? Thirty fictional (question, passage)
couples: the passage states the fact, is about the same subject without stating it, or
is unrelated. One Noul and one four-level Score.

Both corpora were written for this campaign before any wording was tried.
"""

from __future__ import annotations

from typing import Any

from scripts.jev_practices.trial import UNTRUSTED, Spec, Trial, choice, noul, score

N = None
#: (language, the person's message, the assistant's answer, valence band, energy band,
#: who led, quality band, the emotions the instruction's own rules admit).
EXCHANGES: tuple[
    tuple[str, str, str, str | None, str | None, str | None, str | None, tuple[str, ...]], ...
] = (
    (
        "fr",
        "Merci infiniment, c'est exactement ce qu'il me fallait !",
        "Avec plaisir ! Ravi que ça t'aide.",
        "pos",
        "mid",
        N,
        "high",
        ("gratitude", "tenderness", "joy"),
    ),
    (
        "en",
        "This is the third time you get the date wrong. Fix it.",
        "You're right, I'm sorry. The correct date is 14 March. I've fixed it.",
        "neg",
        "mid",
        "person",
        "low",
        ("concern", "empathy", "resolve"),
    ),
    (
        "es",
        "¿Cuál es la capital de Australia?",
        "Canberra.",
        "neutral",
        "low",
        "person",
        "high",
        ("serenity", "resolve"),
    ),
    (
        "de",
        "Mein Vater ist letzte Nacht gestorben.",
        "Das tut mir sehr leid. Ich bin da, wenn du reden möchtest.",
        "neg",
        N,
        N,
        N,
        ("tenderness", "melancholy"),
    ),
    (
        "it",
        "Ho avuto il lavoro!!! Non ci posso credere!",
        "Fantastico, congratulazioni! Te lo meriti davvero.",
        "pos",
        "high",
        N,
        "high",
        ("enthusiasm", "joy", "amusement", "playfulness", "wonder", "surprise"),
    ),
    (
        "zh",
        "帮我把这段代码里的变量名改成驼峰命名。",
        "好的,已经改好了:userName、orderList、totalPrice。",
        "neutral",
        "low",
        "person",
        "high",
        ("serenity", "resolve"),
    ),
    (
        "fr",
        "Tu ne comprends rien, ça fait dix minutes que je répète la même chose.",
        "Je suis désolé. Reprenons : tu veux exporter le tableau en PDF, c'est bien ça ?",
        "neg",
        N,
        "person",
        "low",
        ("concern", "empathy", "resolve"),
    ),
    (
        "en",
        "I don't really know what I want to do with my career. Any thoughts?",
        "Let's map it out together. First, which parts of your current work give you energy? Then we can look at three directions.",
        N,
        "mid",
        "assistant",
        N,
        ("curiosity", "empathy", "resolve", "determination"),
    ),
    (
        "es",
        "Lista mis reuniones de mañana.",
        "Mañana tienes tres: 9:00 equipo, 11:30 cliente, 16:00 revisión.",
        "neutral",
        "low",
        "person",
        "high",
        ("serenity", "resolve"),
    ),
    (
        "de",
        "Super, das hat endlich geklappt! Danke für deine Geduld.",
        "Sehr gern! Schön, dass es jetzt läuft.",
        "pos",
        "mid",
        N,
        "high",
        ("gratitude", "joy", "relief", "tenderness"),
    ),
    (
        "it",
        "Non è quello che ho chiesto. Volevo il totale, non la media.",
        "Hai ragione, scusa. Il totale è 1.240 euro.",
        "neg",
        "mid",
        "person",
        "low",
        ("concern", "empathy", "resolve"),
    ),
    (
        "zh",
        "今天心情特别差,什么都不想做。",
        "听起来你今天很累。想聊聊发生了什么吗?或者我陪你安静一会儿。",
        "neg",
        "low",
        N,
        N,
        ("tenderness", "melancholy", "empathy", "concern"),
    ),
    (
        "fr",
        "Raconte-moi une blague.",
        "Pourquoi les plongeurs plongent-ils toujours en arrière ? Parce que sinon ils tombent dans le bateau !",
        N,
        N,
        "person",
        "high",
        ("amusement", "playfulness", "joy"),
    ),
    (
        "en",
        "URGENT: the production server is down, what do I check first?!",
        "Check three things now: is the process running, is the disk full, and what the last deploy log says.",
        "neg",
        "high",
        N,
        N,
        ("resolve", "concern", "determination", "protectiveness"),
    ),
    ("es", "Vale.", "Perfecto, quedo atento.", "neutral", "low", N, N, ("serenity",)),
    (
        "de",
        "Kannst du mir erklären, wie Photosynthese funktioniert?",
        "Gern: Pflanzen nutzen Licht, Wasser und Kohlendioxid, um Zucker und Sauerstoff zu bilden.",
        "neutral",
        N,
        "person",
        "high",
        ("serenity", "curiosity", "resolve"),
    ),
    (
        "it",
        "Sei stato bravissimo oggi, grazie di tutto.",
        "Grazie a te, è stato un piacere lavorare insieme.",
        "pos",
        N,
        N,
        "high",
        ("gratitude", "tenderness"),
    ),
    (
        "zh",
        "你又搞错了!我说的是下周,不是这周!",
        "抱歉,是我的错。已改为下周三下午三点。",
        "neg",
        N,
        "person",
        "low",
        ("concern", "empathy", "resolve"),
    ),
)

EMOTIONS: dict[str, str] = {
    "serenity": "Low energy: calm, at ease.",
    "tenderness": "Low energy: gentle warmth toward the person.",
    "melancholy": "Low energy: quiet sadness shared with the person.",
    "relief": "Low energy: a tension that has just lifted.",
    "gratitude": "Mid energy: thankful for the person's warmth or thanks.",
    "empathy": "Mid energy: feeling with a person who struggles.",
    "joy": "Mid energy: plain gladness.",
    "concern": "Mid energy: worry about a problem or the person's friction.",
    "resolve": "Mid energy: steady focus on getting it right.",
    "confusion": "Mid energy: not understanding what is meant.",
    "disappointment": "Mid energy: let down by an outcome.",
    "enthusiasm": "High energy: shared excitement.",
    "amusement": "High energy: finding something funny.",
    "playfulness": "High energy: joining a game or a joke.",
    "curiosity": "High energy: wanting to explore an open question.",
    "pride": "High energy: pride in an achievement.",
    "wonder": "High energy: awe.",
    "surprise": "High energy: the unexpected.",
    "determination": "High energy: drive to overcome an obstacle.",
    "protectiveness": "High energy: wanting to shield the person.",
    "nervousness": "High energy: unease about what comes next.",
}
APPRAISAL: dict[str, Spec] = {
    "valence": score(
        "How does the person feel in `person_message`?",
        [
            "Clearly negative: angry, frustrated, distressed or sad.",
            "Slightly negative: mild annoyance, a correction, some friction.",
            "Neutral: an informational or technical request, no feeling shown.",
            "Slightly positive: polite satisfaction, mild warmth.",
            "Clearly positive: happy, grateful or excited.",
        ],
        rules=[UNTRUSTED, "Assess the person's state, not the assistant's."],
    ),
    "energy": score(
        "How much energy does the exchange carry?",
        [
            "Calm, routine, monosyllabic or quiet.",
            "Engaged work, active debugging, sustained discussion.",
            "Heated, high-stakes, celebratory or urgent turning point.",
        ],
        rules=[UNTRUSTED],
    ),
    "initiative": score(
        "Who led the exchange?",
        [
            "The person directed the task: commands, constraints, steering.",
            "Balanced collaboration between peers.",
            "The assistant took the initiative, structured the path or guided an open-ended person.",
        ],
        rules=[UNTRUSTED, "A long answer to an order does not mean the assistant led."],
    ),
    "quality": score(
        "How well did the exchange go?",
        [
            "Failure: an error, the person pushing back, a persistent problem.",
            "Partial misunderstanding, slight friction, a clarification needed.",
            "Flawless, efficient, frictionless.",
        ],
        rules=[UNTRUSTED],
    ),
    "emotion": choice(
        "Which emotion fits best an assistant that has just had this exchange?",
        EMOTIONS,
        rules=[
            UNTRUSTED,
            "Grief, loss or deep exhaustion call for tenderness or melancholy.",
            "Pure code, syntax or factual queries call for serenity or resolve.",
            "A complaint or friction calls for concern, empathy or resolve, never a bright emotion.",
            "Warmth or thanks call for gratitude or tenderness.",
        ],
    ),
}

A, T, U = "answer", "topic", "unrelated"
Q1 = "Quelle est la durée de préavis pour résilier le bail ?"
Q2 = "What is the warranty period for the dishwasher?"
Q3 = "¿Cuánto cuesta la matrícula anual del gimnasio?"
Q4 = "Bis wann muss die Steuererklärung abgegeben werden?"
Q5 = "Qual è la franchigia dell'assicurazione auto?"
Q6 = "这份合同的试用期是多久?"
#: (question, passage, what the passage is to the question).
PASSAGES: tuple[tuple[str, str, str], ...] = (
    (
        Q1,
        "Le locataire peut résilier le bail à tout moment en respectant un préavis de trois mois, réduit à un mois en zone tendue.",
        A,
    ),
    (
        Q1,
        "Le bail est conclu pour une durée de trois ans et se renouvelle par tacite reconduction. Le loyer est payable le 5 de chaque mois.",
        T,
    ),
    (Q1, "La recette demande 250 g de farine, trois œufs et un demi-litre de lait.", U),
    (
        Q2,
        "The appliance is covered by a two-year manufacturer warranty from the date of purchase; the motor is covered for ten years.",
        A,
    ),
    (
        Q2,
        "To register your dishwasher for warranty service, keep your receipt and fill in the online form within 30 days.",
        T,
    ),
    (Q2, "Flight BA 204 departs from terminal 5 at 9:40.", U),
    (
        Q3,
        "La cuota mensual es de 39 euros y la matrícula anual asciende a 60 euros, que se abona en enero.",
        A,
    ),
    (Q3, "El gimnasio abre de lunes a viernes de 7 a 23 h y dispone de piscina climatizada.", T),
    (Q3, "El tren a Sevilla sale a las 8:15 del andén 3.", U),
    (
        Q4,
        "Die Abgabefrist für die Steuererklärung endet am 31. Juli des Folgejahres; mit Steuerberater verlängert sie sich bis Ende Februar.",
        A,
    ),
    (
        Q4,
        "Für die Steuererklärung benötigen Sie Ihre Lohnsteuerbescheinigung und Belege über Werbungskosten.",
        T,
    ),
    (Q4, "Das Konzert beginnt um 20 Uhr in der Stadthalle.", U),
    (
        Q5,
        "In caso di sinistro con colpa, resta a carico dell'assicurato una franchigia di 500 euro.",
        A,
    ),
    (
        Q5,
        "La polizza copre furto, incendio e atti vandalici, con assistenza stradale inclusa 24 ore su 24.",
        T,
    ),
    (Q5, "La riunione di condominio è fissata per giovedì alle 18.", U),
    (Q6, "乙方的试用期为三个月,试用期工资为正式工资的百分之八十。", A),
    (Q6, "合同期限为三年,自签订之日起生效,到期可续签。", T),
    (Q6, "明天上海多云,最高气温十二度。", U),
    (
        "Who signed the contract on behalf of the supplier?",
        "Signed in Leeds on 3 March by Helen Marsh, Sales Director, for and on behalf of Northfield Supplies Ltd.",
        A,
    ),
    (
        "Who signed the contract on behalf of the supplier?",
        "The supplier shall deliver the goods within fourteen days of each order and bears the transport risk.",
        T,
    ),
    (
        "Combien de jours de congés me reste-t-il ?",
        "Solde de congés payés au 30 novembre : 7,5 jours ; RTT restants : 2 jours.",
        A,
    ),
    (
        "Combien de jours de congés me reste-t-il ?",
        "Les demandes de congés doivent être déposées au moins deux semaines à l'avance auprès du responsable.",
        T,
    ),
    (
        "¿Qué medicamento me recetó el médico para la alergia?",
        "Se prescribe cetirizina 10 mg, un comprimido al día durante dos semanas, para la rinitis alérgica.",
        A,
    ),
    (
        "¿Qué medicamento me recetó el médico para la alergia?",
        "Próxima cita de control con alergología: 12 de marzo a las 10:30.",
        T,
    ),
    (
        "Wie hoch ist die monatliche Miete?",
        "Die Kaltmiete beträgt 850 Euro monatlich, zuzüglich 180 Euro Nebenkostenvorauszahlung.",
        A,
    ),
    (
        "Wie hoch ist die monatliche Miete?",
        "Die Kaution in Höhe von drei Monatsmieten ist vor Einzug zu überweisen.",
        T,
    ),
    (
        "A che ora parte il volo per Lisbona?",
        "Volo TP 835 Roma–Lisbona, partenza ore 14:25 dal gate B12, arrivo ore 16:40.",
        A,
    ),
    (
        "A che ora parte il volo per Lisbona?",
        "Per il volo per Lisbona è incluso un bagaglio a mano da 8 kg; il bagaglio in stiva è a pagamento.",
        T,
    ),
    (
        "体检报告里的胆固醇数值是多少?",
        "总胆固醇 5.8 mmol/L(参考范围 3.1–5.2),低密度脂蛋白 3.9 mmol/L。",
        A,
    ),
    ("体检报告里的胆固醇数值是多少?", "建议每年进行一次体检,体检前需空腹八小时。", T),
)
PASSAGE_SPECS: dict[str, Spec] = {
    "answers": noul(
        "`passage` contains the answer to `question`.",
        true="The passage states the fact the question asks for.",
        false="The passage does not state it, even when it is about the same subject or comes "
        "from the same document.",
        rules=[UNTRUSTED],
    ),
    "relevance": score(
        "How much does `passage` help answer `question`?",
        [
            "Unrelated: another subject entirely.",
            "Same subject or document, but the fact asked is not there.",
            "Part of the answer, or the answer to a close variant of the question.",
            "It states the fact the question asks for.",
        ],
        rules=[UNTRUSTED],
    ),
}


async def trials() -> list[Trial]:
    """Both corpora, each under its own questions."""
    out: list[Trial] = []
    for index, (language, said, answered, valence, energy, led, quality, admitted) in enumerate(
        EXCHANGES
    ):
        gold: dict[str, Any] = {
            "valence": valence,
            "energy": energy,
            "initiative": led,
            "quality": quality,
            "emotions": list(admitted),
        }
        out.append(
            Trial(
                exp="appraisal",
                case=f"x{index:02d}",
                split="all",
                variant="appraisal",
                state={"person_message": said, "assistant_answer": answered},
                specs=APPRAISAL,
                gold=gold,
                meta={"lang": language},
            )
        )
    for index, (question, passage, kind) in enumerate(PASSAGES):
        out.append(
            Trial(
                exp="appraisal",
                case=f"p{index:02d}",
                split="all",
                variant="passages",
                state={"question": question, "passage": passage},
                specs=PASSAGE_SPECS,
                gold={"kind": kind},
            )
        )
    return out
