/**
 * The discussion header's controls: ONE shape and ONE height.
 *
 * The owner, 2026-11-24, over a capture of the header: « il faut uniformiser.
 * Aligner sur le bouton "Principale" pour forme et hauteur ». The discussion
 * selector was 40 px with the controls' radius (`rounded-lg`, the
 * control-radius guard); beside it the hands-free badge was 32 px, the context
 * gauge and the knowledge badge 30 px pills. Every control of the row now
 * reads these two strings, so none can drift from its neighbours again.
 */

/** The selector's height and the controls' radius; each control keeps its tone. */
export const HEADER_CONTROL_SHAPE = 'h-10 rounded-lg';

/**
 * The neutral tone the hands-free badge (off), the context gauge and the
 * knowledge badge share (owner rule 2026-08-07: a badge that changes colour as
 * a conversation grows reads as an alert; the gauge's arc carries the colour).
 * Its edge is the one neutral line colour (owner rule 2026-10-21,
 * `neutral-line-colour.guard.test.ts`): a pill was exempt from it, a control
 * with the controls' radius is not.
 */
export const HEADER_BADGE_TONE = 'border border-border bg-muted/50 text-muted-foreground shadow-sm';
