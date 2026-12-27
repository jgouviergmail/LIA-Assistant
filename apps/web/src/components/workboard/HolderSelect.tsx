'use client';
/**
 * Who holds a ticket, as a control (ADR-276, D77, D79).
 *
 * The owner may hand a ticket to anybody they are connected to, to LIA, or
 * take it back. ONE component for the panel's field and for a card where
 * nothing drags (a phone, lot 19): the two must never offer two different
 * sets of holders. The application's own listbox, like `StatusSelect` and for
 * the same reason (lot 20): each holder wears the glyph the card's badge
 * already gives it — the spark, the person, the two people — before the name.
 *
 * A holder who is not the owner gets no list at all: the service lets them
 * hand the ticket BACK and nothing else, and a menu whose every entry but one
 * is refused is a question with one answer — the panel offers the return as
 * a button instead.
 *
 * A ticket filed in a built-in lane is held by the ADMINISTRATION, and the
 * lane decides it: there is no list then, `HeldByAdministration` states the
 * holder as a FACT. A list nobody can open is a control the keyboard skips
 * and a question with no answer; taking the ticket out of its lane is what
 * gives the choice back, and the caller may say so under the fact.
 */
import { useTranslation } from 'react-i18next';

import { GlyphSelect, type GlyphItem } from '@/components/workboard/GlyphSelect';
import type { PeerName } from '@/lib/workboard/display';
import { partyIcon } from '@/lib/workboard/icons';

export interface HolderSelectProps {
  /** `me`, `lia` or a peer id — what `heldBy` returns for a holder one can choose. */
  value: string;
  peers: readonly PeerName[];
  /** The accessible name — a card in a list needs to say WHICH ticket. */
  label: string;
  /** The choice, as `assignPatch` reads it. */
  onChange: (choice: string) => void;
  /** Visually hide the label; it stays in the accessibility tree. */
  hideLabel?: boolean;
  id?: string;
  /** The keyboard's mark on a list a re-read moves (`GlyphSelect`). */
  focusKey?: string;
  className?: string;
}

/** The badge's glyph, at the size of the line it sits on. */
const GLYPH = 'h-3.5 w-3.5 shrink-0';

/**
 * The holder of a ticket filed in a built-in lane, stated as a fact.
 *
 * @param hint - What to say under it, e.g. how the choice comes back.
 */
export function HeldByAdministration({ hint }: { hint?: string }) {
  const { t } = useTranslation();
  return (
    <div className="space-y-2">
      {/* A fact, not a field: a `<label>` with no control would name nothing. */}
      {/* The label's own type, so the caption sits on the line of the labels beside it. */}
      <p className="text-sm font-medium leading-none">{t('workboard.form.assignee')}</p>
      <p className="flex min-h-10 items-center gap-2 text-sm" data-testid="wb-holder-fact">
        {partyIcon('admin', 'h-4 w-4 shrink-0')}
        {t('workboard.party.admin')}
      </p>
      {hint !== undefined && <p className="text-xs text-muted-foreground">{hint}</p>}
    </div>
  );
}

export function HolderSelect({
  value,
  peers,
  label,
  onChange,
  hideLabel = true,
  id,
  focusKey,
  className,
}: HolderSelectProps) {
  const { t } = useTranslation();
  const items: GlyphItem[] = [
    { value: 'me', glyph: partyIcon('me', GLYPH), text: t('workboard.party.me') },
    { value: 'lia', glyph: partyIcon('lia', GLYPH), text: t('workboard.party.lia') },
    ...peers.map(peer => ({
      value: peer.peer_id,
      glyph: partyIcon('peer', GLYPH),
      text: peer.peer_display_name,
    })),
  ];
  // A holder the list cannot name — the connections are still in flight, or
  // one has just gone — is named « somebody else » rather than left blank:
  // a listbox whose value matches no item renders an EMPTY trigger, right
  // under a badge that says the ticket is held. `assigneeParty` already
  // resolves the same id to `unknown` for that badge; this keeps the two
  // reading alike. Last, and only because it IS the current value.
  if (!items.some(item => item.value === value)) {
    items.push({
      value,
      glyph: partyIcon('unknown', GLYPH),
      text: t('workboard.party.unknown'),
      // Shown, never takeable: choosing it would send an id the server does
      // not accept, and it is the value already in force anyway.
      disabled: true,
    });
  }
  return (
    <GlyphSelect
      id={id}
      focusKey={focusKey}
      label={label}
      hideLabel={hideLabel}
      value={value}
      items={items}
      className={className}
      onChange={onChange}
    />
  );
}
