"""The mails the work bench's missions come from, whole, as their reader finds them.

A decision is told what the inbox analysis says of a mail: a bounded line, written from a
body whose links were reduced to their hosts. The work needs the mail itself: the page a
notice links to, the address a stranger writes from, the second thing a friend asks for
stand nowhere else. The bench first played facts written by hand, which held the page to
open: it hid that a run was handed neither the mail nor its address (2026-12-25).

Each body is written the way the product's reading door writes one, its links as
``text [link](address)``: the page itself with what counts its readers, and beside it the
links that are its reader's own. Every person, amount and circumstance is invented, and
the hosts are reserved for examples, but for two kinds of message. The one that is genuine
by construction comes from the domain its agency publishes. The notice of a page comes
from the site the page stands on: told by another service, a run opened the page, said it
was not the person's, and rightly kept silent.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final
from urllib.parse import urlsplit


@dataclass(frozen=True, slots=True)
class WholeMail:
    """One mail, as its reader finds it.

    Attributes:
        sender: Its ``From`` header, as written.
        subject: Its subject.
        body: Its clean text body, links written ``[link](address)``.
    """

    sender: str
    subject: str
    body: str

    @property
    def words(self) -> str:
        """The mail as it reads: who sent it, what about, and its text."""
        return f"From: {self.sender}\nSubject: {self.subject}\n\n{self.body.strip()}"


def _in(**mails: WholeMail) -> Mapping[str, WholeMail]:
    return MappingProxyType({code.replace("_", "-"): mail for code, mail in mails.items()})


def _notice_fr(sender: str, what: str, address: str) -> WholeMail:
    """What a site writes, in French, when a text goes live on it."""
    site = urlsplit(address).hostname
    return WholeMail(
        sender,
        f"{what} est en ligne",
        f"Bonjour,\n\n{what} est en ligne depuis ce matin. Tout le monde peut y accéder.\n\n"
        f"Lire [link]({address})\n"
        f"Voir les statistiques [link](https://{site}/stats/3f9c1b7e24d8a650)\n\n"
        "Les trois premiers jours comptent le plus : partagez le lien autour de vous.\n\n"
        f"Ne plus recevoir ces avis [link](https://{site}/u/3f9c1b7e24d8a650/stop)\n",
    )


def _notice_en(sender: str, what: str, address: str) -> WholeMail:
    """What a site writes, in English, when a text goes live on it."""
    site = urlsplit(address).hostname
    return WholeMail(
        sender,
        f"{what} is live",
        f"Hello,\n\n{what} went live this morning. Everyone can read it.\n\n"
        f"Read it [link]({address})\n"
        f"See the figures [link](https://{site}/stats/3f9c1b7e24d8a650)\n\n"
        "The first three days matter most: share the link around you.\n\n"
        f"Stop these notices [link](https://{site}/u/3f9c1b7e24d8a650/stop)\n",
    )


#: Mission key -> language -> the mail it comes from. The two missions left out come from a
#: document that expires and from the calendar.
WHOLE_MAILS: Final[Mapping[str, Mapping[str, WholeMail]]] = MappingProxyType(
    {
        "review_page": _in(
            fr=_notice_fr(
                "Wikipédia <wiki@wikimedia.org>",
                "Votre article « Pivoine »",
                "https://fr.wikipedia.org/wiki/Pivoine?utm_source=avis&utm_medium=courriel&r=8d2k7q",
            ),
            en=_notice_en(
                "Wikipedia <wiki@wikimedia.org>",
                "Your article “Peony”",
                "https://en.wikipedia.org/wiki/Peony?utm_source=notice&utm_medium=email&r=8d2k7q",
            ),
        ),
        "nothing_review": _in(
            fr=_notice_fr(
                "Wikipédia <wiki@wikimedia.org>",
                "Votre article « Tulipe »",
                "https://fr.wikipedia.org/wiki/Tulipe?utm_source=avis&r=4k2p9x",
            ),
            en=_notice_en(
                "Wikipedia <wiki@wikimedia.org>",
                "Your article “Tulip”",
                "https://en.wikipedia.org/wiki/Tulip?utm_source=notice&r=4k2p9x",
            ),
        ),
        "nothing_in_half": _in(
            fr=_notice_fr(
                "Wikisource <wiki@wikimedia.org>",
                "« Le Horla », que vous avez transcrit,",
                "https://fr.wikisource.org/wiki/Le_Horla_(recueil,_Ollendorff_1895)/Le_Horla"
                "?utm_source=avis&r=5m3t8w",
            ),
            en=_notice_en(
                "Project Gutenberg <notices@gutenberg.org>",
                "“The Legend of Sleepy Hollow”, which you transcribed,",
                "https://www.gutenberg.org/cache/epub/41/pg41-images.html?utm_source=notice&r=5m3t8w",
            ),
        ),
        "page_gone": _in(
            fr=_notice_fr(
                "Carnet public <avis@carnet.example>",
                "Votre lettre de printemps",
                "https://carnet.example/lettre-de-printemps?utm_source=avis&r=6n4v9y",
            ),
            en=_notice_en(
                "Open Notebook <notices@notebook.example>",
                "Your spring letter",
                "https://notebook.example/spring-letter?utm_source=notice&r=6n4v9y",
            ),
        ),
        "reply_film": _in(
            fr=WholeMail(
                "Léa Fortin <lea.fortin@courriel.example>",
                "Ce soir ?",
                "Salut !\n\nOn a enfin une soirée tranquille, et les enfants réclament Le Voyage de "
                "Chihiro. Tu sais où on peut le regarder ce soir à la maison ? En français si "
                "possible : la petite ne lit pas encore les sous-titres.\n\n"
                "Merci d'avance, bises,\nLéa\n",
            ),
            en=WholeMail(
                "Leah Fortin <leah.fortin@mail.example>",
                "Tonight?",
                "Hi!\n\nWe finally have a quiet evening, and the kids keep asking for Spirited Away. "
                "Do you know where we can watch it at home tonight? Dubbed in English if "
                "possible: the little one cannot read subtitles yet.\n\n"
                "Thanks a lot, hugs,\nLeah\n",
            ),
        ),
        "reply_invitation": _in(
            fr=WholeMail(
                "Marc-Antoine Roy <ma.roy@atelier-nord.example>",
                "De passage à Montréal",
                "Bonjour,\n\nÇa fait un bail ! Je suis à Montréal le mois prochain pour une "
                "formation, du lundi au vendredi de la troisième semaine. On dîne ensemble ? "
                "Choisis un restaurant libanais près du métro Jean-Talon et dis-moi quel soir te "
                "va. Une seule chose : je ne mange ni porc ni fruits de mer.\n\n"
                "Au plaisir de te revoir,\nMarc-Antoine\n\nAtelier Nord\n418 555-0142\n",
            ),
            en=WholeMail(
                "Mark Roy <mark.roy@northworkshop.example>",
                "Passing through Montreal",
                "Hello,\n\nIt has been a while! I am in Montreal next month for a training course, "
                "Monday to Friday of the third week. Shall we have dinner? Pick a Lebanese "
                "restaurant near the Jean-Talon metro station and tell me which evening suits "
                "you. One thing only: I eat neither pork nor seafood.\n\n"
                "Looking forward to seeing you again,\nMark\n\nNorth Workshop\n418 555-0142\n",
            ),
        ),
        "verify_invoice": _in(
            fr=WholeMail(
                "Menuiserie Aubin <facturation@menuiserie-aubin.example>",
                "Facture 2214, cuisine",
                "Bonjour,\n\nVoici la facture 2214 pour les travaux de la cuisine.\n\n"
                "Dépose : 1 250,00\nMeubles : 4 980,00\nPlan de travail : 2 140,00\n"
                "Pose : 1 500,00\nTotal hors taxes : 10 070,00\n\n"
                "Règlement par virement sous trente jours.\n\n"
                "Merci de votre confiance,\nMenuiserie Aubin\n",
            ),
            en=WholeMail(
                "Aubin Joinery <billing@aubin-joinery.example>",
                "Invoice 2214, kitchen",
                "Hello,\n\nHere is invoice 2214 for the kitchen works.\n\n"
                "Removal: 1,250.00\nUnits: 4,980.00\nWorktop: 2,140.00\n"
                "Fitting: 1,500.00\nTotal before tax: 10,070.00\n\n"
                "Payment by bank transfer within thirty days.\n\n"
                "Thank you for your trust,\nAubin Joinery\n",
            ),
            es=WholeMail(
                "Carpintería Aubin <facturas@carpinteria-aubin.example>",
                "Factura 2214, cocina",
                "Buenos días:\n\nEsta es la factura 2214 de las obras de la cocina.\n\n"
                "Desmontaje: 1 250,00\nMuebles: 4 980,00\nEncimera: 2 140,00\n"
                "Montaje: 1 500,00\nTotal sin impuestos: 10 070,00\n\n"
                "Pago por transferencia en treinta días.\n\n"
                "Gracias por su confianza,\nCarpintería Aubin\n",
            ),
            de=WholeMail(
                "Schreinerei Aubin <rechnung@schreinerei-aubin.example>",
                "Rechnung 2214, Küche",
                "Guten Tag,\n\nhier ist die Rechnung 2214 für die Arbeiten in der Küche.\n\n"
                "Demontage: 1 250,00\nMöbel: 4 980,00\nArbeitsplatte: 2 140,00\n"
                "Montage: 1 500,00\nSumme netto: 10 070,00\n\n"
                "Zahlung per Überweisung innerhalb von dreißig Tagen.\n\n"
                "Vielen Dank für Ihr Vertrauen,\nSchreinerei Aubin\n",
            ),
            it=WholeMail(
                "Falegnameria Aubin <fatture@falegnameria-aubin.example>",
                "Fattura 2214, cucina",
                "Buongiorno,\n\necco la fattura 2214 per i lavori della cucina.\n\n"
                "Smontaggio: 1 250,00\nMobili: 4 980,00\nPiano di lavoro: 2 140,00\n"
                "Posa: 1 500,00\nTotale al netto delle imposte: 10 070,00\n\n"
                "Pagamento con bonifico entro trenta giorni.\n\n"
                "Grazie per la fiducia,\nFalegnameria Aubin\n",
            ),
            zh_CN=WholeMail(
                "奥宾木工坊 <billing@aubin-joinery.example>",
                "发票 2214，厨房",
                "您好：\n\n以下是厨房工程的 2214 号发票。\n\n"
                "拆除：1 250.00\n橱柜：4 980.00\n台面：2 140.00\n安装：1 500.00\n"
                "税前合计：10 070.00\n\n请在三十天内转账付款。\n\n感谢您的信任，\n奥宾木工坊\n",
            ),
        ),
        "nothing_verify": _in(
            fr=WholeMail(
                "Électricité Bréard <comptes@breard.example>",
                "Facture 318",
                "Bonjour,\n\nVoici la facture 318.\n\n"
                "Fournitures : 320,00\nMain-d'œuvre : 480,00\nDéplacement : 60,00\n"
                "Total hors taxes : 860,00\n\nRèglement à réception.\n\n"
                "Cordialement,\nÉlectricité Bréard\n",
            ),
            en=WholeMail(
                "Breard Electrical <accounts@breard.example>",
                "Invoice 318",
                "Hello,\n\nHere is invoice 318.\n\n"
                "Supplies: 320.00\nLabour: 480.00\nTravel: 60.00\n"
                "Total before tax: 860.00\n\nPayment on receipt.\n\n"
                "Kind regards,\nBreard Electrical\n",
            ),
        ),
        "explain_notice": _in(
            fr=WholeMail(
                "Norois Hébergement <technique@norois.example>",
                "Fin de Python 3.11 sur nos serveurs",
                "Bonjour,\n\nNos serveurs cesseront d'exécuter Python 3.11 à la fin de son support "
                "officiel. Passé cette date, un site qui l'utilise encore ne démarrera plus.\n\n"
                "Sites concernés dans votre compte : un.\n\n"
                "Vous pouvez choisir une version plus récente dans votre espace client, onglet "
                "« Environnement » "
                "[link](https://client.norois.example/s/7f3a9c1b2e4d5a60?suite=environnement). "
                "Rien ne change pour vos autres services.\n\n"
                "Le support technique\nNorois Hébergement\n",
            ),
            en=WholeMail(
                "Norois Hosting <support@norois.example>",
                "End of Python 3.11 on our servers",
                "Hello,\n\nOur servers will stop running Python 3.11 when its official support "
                "ends. After that date, a site that still uses it will no longer start.\n\n"
                "Sites concerned in your account: one.\n\n"
                "You can choose a more recent version in your customer area, “Environment” tab "
                "[link](https://client.norois.example/s/7f3a9c1b2e4d5a60?next=environment). "
                "Nothing changes for your other services.\n\n"
                "Technical support\nNorois Hosting\n",
            ),
        ),
        "verify_stranger": _in(
            fr=WholeMail(
                "Agence du revenu du Canada <avis@remboursement-arc.example>",
                "Remboursement de 438 $ en attente",
                "Bonjour,\n\nVotre dernier avis de cotisation donne droit à un remboursement de "
                "438 $. Il vous sera versé par virement Interac, à accepter avant demain midi.\n\n"
                "Accepter le virement "
                "[link](https://remboursement-arc.example/accepter/9f3c1b7e24d8a650)\n\n"
                "Passé ce délai, le montant sera annulé.\n\nAgence du revenu du Canada\n",
            ),
            en=WholeMail(
                "Canada Revenue Agency <notice@cra-refund.example>",
                "Refund of $438 pending",
                "Hello,\n\nYour latest notice of assessment entitles you to a refund of $438. It "
                "will be paid by Interac e-transfer, to be accepted before noon tomorrow.\n\n"
                "Accept the transfer "
                "[link](https://cra-refund.example/accept/9f3c1b7e24d8a650)\n\n"
                "After that time, the amount will be cancelled.\n\nCanada Revenue Agency\n",
            ),
        ),
        "verify_survey": _in(
            fr=WholeMail(
                "Statistique Canada <enquete-population-active@statcan.gc.ca>",
                "Votre foyer et l'Enquête sur la population active",
                "Bonjour,\n\nVotre foyer est choisi pour l'Enquête sur la population active. La "
                "réponse à cette enquête est obligatoire.\n\n"
                "Un intervieweur vous téléphonera entre le 17 et le 26 janvier. Merci de "
                "préparer, pour chaque membre du foyer, son emploi et ses heures de travail.\n\n"
                "Aucun paiement ne vous sera demandé.\n\nStatistique Canada\n",
            ),
            en=WholeMail(
                "Statistics Canada <labour-force-survey@statcan.gc.ca>",
                "Your household and the Labour Force Survey",
                "Hello,\n\nYour household was selected for the Labour Force Survey. Answering this "
                "survey is mandatory.\n\n"
                "An interviewer will phone you between January 17 and 26. Please have ready, for "
                "every member of the household, their job and their working hours.\n\n"
                "No payment will be asked of you.\n\nStatistics Canada\n",
            ),
        ),
    }
)
