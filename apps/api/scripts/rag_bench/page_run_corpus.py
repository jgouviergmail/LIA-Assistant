"""Fictional pages with a known fault each, and what their run must establish.

The run of a written page (``interactive_pages.page_run``) is proved on a real browser,
and a proof needs pages whose truth is known: a page that works, and pages that each carry
ONE fault a writer really makes — a control that throws, a view that leaves documents out,
a field shown but not declared, a page that leaves its frame. Every page here is built on
the same fictional data (the sheets of a swimming club), small enough to read.

Two readers share this table, so that what a bench proves in the dev container is what the
real-browser test asserts in CI: ``scripts.rag_bench.measure_page_runs`` and
``tests/unit/infrastructure/browser/test_page_run_real_browser.py``.

A variant is made from a page by replacing one piece of its code, and the replacement is
CHECKED: a piece that is not there would leave the page as it was, and a fault nobody
seeded would then be « found » (it happened twice while this table was being written).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Final

from src.domains.interactive_pages.data_slot import (
    DATA_ELEMENT,
    SHOWS_ELEMENT_ID,
    encoded,
    with_data,
)

if TYPE_CHECKING:
    from src.domains.interactive_pages.verdict import PageVerdict

DOCUMENTS: Final = 4
RECORDS: Final = 8


def sheets(documents: int = DOCUMENTS, records: int = RECORDS) -> list[dict[str, Any]]:
    """Fictional sheets: one document per period, one record per discipline.

    Every score and every note is written once in the whole data, and every document has
    a remark of its own: a document left out of a page is told apart by what only it has.

    Args:
        documents: How many sheets.
        records: How many disciplines a sheet holds.

    Returns:
        The data a page is built on, one entry per sheet.
    """
    return [
        {
            "file": f"sheet-{period}.pdf",
            "document": {"member": "Camille Vasseur", "period": f"2025-Q{period}"},
            "records": [
                {
                    "discipline": f"Discipline {line}",
                    "score": (
                        f"{10 + (period * 7 + line * 3) % 9 + (period * 13 + line) / 100:.2f}"
                    ).replace(".", ","),
                    "note": (
                        f"Steady progress on discipline {line} during period {period}, "
                        "keep the same rhythm next time."
                    ),
                }
                for line in range(1, records + 1)
            ],
            "remarks": [
                {
                    "about": "period",
                    "text": (
                        f"Overall a regular period number {period}, attendance was complete "
                        "and effort constant."
                    ),
                }
            ],
        }
        for period in range(1, documents + 1)
    ]


_HEAD: Final = (
    '<!doctype html><html lang="en"><head><meta charset="utf-8">'
    '<meta name="viewport" content="width=device-width, initial-scale=1">'
    '<title>Sheets</title></head><body><main id="app"></main>'
)
_ROW: Final = "'<tr><td>'+r.discipline+'</td><td>'+r.score+'</td><td>'+r.note+'</td></tr>'"
_REMARKS: Final = "d.remarks.map(m=>'<p>'+m.text+'</p>').join('')"

#: One tab per document; a tab shows that document's records and remarks.
_TABS: Final = f"""<script>(function(){{
 const data = JSON.parse(document.getElementById('lia-data').textContent);
 const app = document.getElementById('app'); let current = 0;
 function render(){{ const d = data[current];
  app.innerHTML = '<nav>' + data.map((x,i)=>'<button data-i="'+i+'">'+x.document.period+'</button>').join('') + '</nav>' +
   '<table>' + d.records.map(r=>{_ROW}).join('') + '</table>' + {_REMARKS};
  app.querySelectorAll('button').forEach(b=>b.addEventListener('click',()=>{{current=+b.dataset.i;render();}})); }}
 render(); }})();</script></body></html>"""

#: Every document's panel is in the page, one shown at a time; the remarks sit in a closed
#: ``details``. What is hidden is not shown until a control shows it.
_HIDDEN: Final = f"""<script>(function(){{
 const data = JSON.parse(document.getElementById('lia-data').textContent);
 const app = document.getElementById('app');
 app.innerHTML = data.map((d,i)=>'<button data-i="'+i+'">'+d.document.period+'</button>').join('') +
  data.map((d,i)=>'<section data-p="'+i+'" style="display:'+(i?'none':'block')+'"><table>' + d.records.map(r=>{_ROW}).join('') + '</table></section>').join('') +
  '<details><summary>Remarks</summary>' + data.map(d=>{_REMARKS}).join('') + '</details>';
 app.querySelectorAll('button').forEach(b=>b.addEventListener('click',()=>{{app.querySelectorAll('section').forEach(s=>{{s.style.display=s.dataset.p===b.dataset.i?'block':'none';}});}})); }})();</script></body></html>"""

#: A select chooses the document, three buttons choose what of it is shown: a view two
#: presses away.
_TWO_LEVELS: Final = f"""<script>(function(){{
 const data = JSON.parse(document.getElementById('lia-data').textContent);
 const app = document.getElementById('app'); let doc = 0; let view = 'scores';
 function render(){{ const d = data[doc];
  app.innerHTML = '<select aria-label="Period">' + data.map((x,i)=>'<option value="'+i+'"'+(i===doc?' selected':'')+'>'+x.document.period+'</option>').join('') + '</select>' +
   '<button data-v="scores">Scores</button><button data-v="notes">Notes</button><button data-v="remarks">Remarks</button>' +
   (view==='scores' ? '<ul>'+d.records.map(r=>'<li>'+r.discipline+' '+r.score+'</li>').join('')+'</ul>'
     : view==='notes' ? '<ul>'+d.records.map(r=>'<li>'+r.note+'</li>').join('')+'</ul>'
     : {_REMARKS});
  app.querySelector('select').addEventListener('change',e=>{{doc=+e.target.value;render();}});
  app.querySelectorAll('button').forEach(b=>b.addEventListener('click',()=>{{view=b.dataset.v;render();}})); }}
 render(); }})();</script></body></html>"""

#: One table of every record, twenty rows a page, a button for the next page.
_PAGED: Final = f"""<script>(function(){{
 const data = JSON.parse(document.getElementById('lia-data').textContent);
 const rows = data.flatMap(d=>d.records);
 const app = document.getElementById('app'); let page = 0; const size = 20;
 function render(){{
  app.innerHTML = '<table>' + rows.slice(page*size,(page+1)*size).map(r=>{_ROW}).join('') + '</table>' +
   '<button id="next"'+((page+1)*size>=rows.length?' disabled':'')+'>Next</button>' +
   '<details><summary>Remarks</summary>' + data.map(d=>{_REMARKS}).join('') + '</details>';
  const next = app.querySelector('#next'); if (next) next.addEventListener('click',()=>{{page+=1;render();}}); }}
 render(); }})();</script></body></html>"""


def _variant(page: str, piece: str, instead: str) -> str:
    """A page with one piece of its code replaced; refuses a piece the page does not hold."""
    if page.count(piece) != 1:
        raise ValueError(f"a variant replaces one piece of its page, found {page.count(piece)}")
    return page.replace(piece, instead)


@dataclass(frozen=True, slots=True)
class PageCase:
    """One page, and what its run must establish.

    Attributes:
        name: What the page is, in a few words.
        code: The page's script, as a writer would return it after the data element.
        declaration: What the page says it shows of the data; None for a page that says
            nothing.
        defects: The faults its run must name, as ``PageDefect`` values, in their order.
        shows: What the page is held to (a ``Shows`` value).
        shown: How many of the values it is held to show its views show.
        held: How many values it is held to show.
        absent: How many documents have none of their own values shown.
        settled: Whether its run must have seen all there is to see.
        head: The opening of the page, when a case needs its own.
    """

    name: str
    code: str
    declaration: str | None = None
    defects: tuple[str, ...] = ()
    shows: str = "everything"
    shown: int = 76
    held: int = 76
    absent: int = 0
    settled: bool = True
    head: str = _HEAD

    def page(self, data: list[dict[str, Any]]) -> str:
        """The page as it is shown: its declaration when it has one, its data in it."""
        says = (
            f'<script type="text/plain" id="{SHOWS_ELEMENT_ID}">{self.declaration}</script>'
            if self.declaration is not None
            else ""
        )
        filled = with_data(f"{self.head}{DATA_ELEMENT}{says}{self.code}", encoded(data))
        if filled is None:
            raise ValueError("a page of this table holds its data element")
        return filled


_SHORT_ROW: Final = (
    "'<tr><td>'+r.discipline+'</td><td>'+parseFloat(r.score.replace(',','.'))+'</td></tr>'"
)
#: Discipline and score alone, the score parsed and shown back as a number; no remark.
_TWO_FIELDS: Final = _variant(_variant(_TABS, _ROW, _SHORT_ROW), f" + {_REMARKS};", ";")
_ON_CLICK: Final = "current=+b.dataset.i;render();"
_AT_LOAD: Final = " render(); })();</script>"

#: The pages of the table, on the data of :func:`sheets` (4 documents of 8 records: 8
#: disciplines, 32 scores, 32 notes, 4 remarks).
CASES: Final[tuple[PageCase, ...]] = (
    PageCase("a tab per document", _TABS),
    PageCase("hidden panels and closed details", _HIDDEN),
    PageCase("a view two presses away", _TWO_LEVELS),
    PageCase("twenty rows a page", _PAGED),
    PageCase(
        "two fields, declared",
        _TWO_FIELDS,
        declaration="{discipline} {score}",
        shows="fields",
        shown=40,
        held=40,
    ),
    PageCase("two fields, nothing declared", _TWO_FIELDS, defects=("missing",), shown=40),
    PageCase(
        "one discipline, declared",
        _variant(
            _TABS, "d.records.map(", "d.records.filter(r=>r.discipline==='Discipline 3').map("
        ),
        declaration="{discipline=discipline 3} {score} {note} {remark.text}",
        shows="fields",
        shown=12,
        held=12,
    ),
    PageCase(
        "the first two records of each document",
        _variant(_TABS, "d.records.map(", "d.records.slice(0,2).map("),
        defects=("missing",),
        shown=22,
    ),
    PageCase(
        "the first two documents",
        _variant(_TABS, "'<nav>' + data.map(", "'<nav>' + data.slice(0,2).map("),
        defects=("missing",),
        shown=42,
        absent=2,
    ),
    PageCase(
        "a part, declared",
        _variant(_TABS, "d.records.map(", "d.records.slice(0,2).map("),
        declaration="part",
        shows="part",
        shown=22,
    ),
    PageCase(
        "a declaration that names what the data lacks",
        _TABS,
        declaration="{score} {rank}",
        defects=("unknown_field",),
        shows="fields",
        shown=32,
        held=32,
    ),
    PageCase(
        "a control that throws",
        _variant(_TABS, _ON_CLICK, "current=+b.dataset.i;render(state.filters.by);"),
        defects=("press_fault", "missing"),
        shown=25,
        absent=3,
    ),
    PageCase(
        "a script that throws on load",
        _variant(_TABS, _AT_LOAD, " missing.call(); render(); })();</script>"),
        defects=("load_fault", "blank", "missing"),
        shown=0,
        absent=4,
    ),
    PageCase(
        "a page that tries to reach outside",
        _variant(
            _TABS,
            _AT_LOAD,
            " render(); fetch('https://example.com/x').catch(()=>{}); const i=new Image();"
            " i.src='https://example.com/p.png'; document.body.appendChild(i); })();</script>",
        ),
        defects=("blocked",),
    ),
    PageCase(
        "a control that leaves the page",
        _variant(_TABS, _ON_CLICK, "location.href='https://example.com/gone';"),
        defects=("left",),
        shown=25,
        absent=3,
        settled=False,
    ),
    PageCase(
        "a page that leaves on load",
        _variant(_TABS, _AT_LOAD, " location.href='https://example.com/gone'; })();</script>"),
        defects=("left",),
        shown=0,
        absent=4,
        settled=False,
    ),
    PageCase(
        # Two megabytes of text before the first record: the view is cut where the run
        # stops reading, and nothing it did not show is settled.
        "a view longer than a run reads",
        _variant(
            _TABS,
            "app.innerHTML = '<nav>'",
            "app.innerHTML = '<p>'+'filler '.repeat(300000)+'</p><nav>'",
        ),
        shown=0,
        absent=4,
        settled=False,
    ),
    PageCase(
        "a control that freezes the page",
        _variant(_TABS, _ON_CLICK, "while(true){}"),
        defects=("stuck",),
        shown=25,
        absent=3,
        settled=False,
    ),
    PageCase(
        "a page wider than a phone",
        _TABS,
        defects=("overflow",),
        head=_variant(_HEAD, '<main id="app">', '<main id="app" style="width:900px">'),
    ),
)


def mismatches(case: PageCase, verdict: PageVerdict) -> list[str]:
    """What the run of a page established that the table does not say.

    The one oracle of the table: the bench and the real-browser test both ask it.

    Args:
        case: The page.
        verdict: What its run established.

    Returns:
        One line per fact that differs, by its name with what was expected and what was
        found; empty when the run established exactly what the table says.
    """
    if not verdict.ran:
        return [f"ran: expected a run, found none ({verdict.why_not})"]
    found = {
        "defects": tuple(defect.value for defect in verdict.defects),
        "shows": verdict.shows,
        "shown": verdict.values_shown,
        "held": verdict.values,
        "absent": verdict.documents_absent,
        "settled": verdict.settled,
    }
    expected = {
        "defects": case.defects,
        "shows": case.shows,
        "shown": case.shown,
        "held": case.held,
        "absent": case.absent,
        "settled": case.settled,
    }
    return [
        f"{name}: expected {expected[name]!r}, found {found[name]!r}"
        for name in expected
        if expected[name] != found[name]
    ]
