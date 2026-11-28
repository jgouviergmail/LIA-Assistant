"""Insert direct Office properties in schema order without rewriting their siblings.

The OOXML sequences match python-docx's CT_PPr/CT_RPr declarations. These bounded
lxml trees retain properties the editor does not expose, including section settings.
The independent Open XML SDK validates the resulting package in qualification.
"""

from lxml import etree

from src.domains.writing.word_package import WORD

_PROPERTY_ORDER = {
    WORD
    + "pPr": (
        "pStyle keepNext keepLines pageBreakBefore framePr widowControl numPr "
        "suppressLineNumbers pBdr shd tabs suppressAutoHyphens kinsoku wordWrap "
        "overflowPunct topLinePunct autoSpaceDE autoSpaceDN bidi adjustRightInd "
        "snapToGrid spacing ind contextualSpacing mirrorIndents suppressOverlap "
        "jc textDirection textAlignment textboxTightWrap outlineLvl divId cnfStyle "
        "rPr sectPr pPrChange"
    ).split(),
    # A paragraph mark's run properties (CT_ParaRPr) open with its own revision record.
    WORD
    + "rPr": (
        "ins del moveFrom moveTo "
        "rStyle rFonts b bCs i iCs caps smallCaps strike dstrike outline shadow "
        "emboss imprint noProof snapToGrid vanish webHidden color spacing w kern "
        "position sz szCs highlight u effect bdr shd fitText vertAlign rtl cs em "
        "lang eastAsianLayout specVanish oMath rPrChange"
    ).split(),
}
_RANKS = {
    parent: {WORD + name: rank for rank, name in enumerate(names)}
    for parent, names in _PROPERTY_ORDER.items()
}


def property_element(properties: etree._Element, tag: str) -> etree._Element:
    """Return a unique property, inserting a missing one before its schema successors."""
    matches = properties.findall(tag)
    if matches:
        prop, *duplicates = matches
        for duplicate in duplicates:
            properties.remove(duplicate)
        return prop
    ranks = _RANKS[properties.tag]
    rank = ranks[tag]
    position = next(
        (index for index, child in enumerate(properties) if ranks.get(child.tag, -1) > rank),
        len(properties),
    )
    prop = etree.Element(tag)
    properties.insert(position, prop)
    return prop
