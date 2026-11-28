'use client';

/**
 * useFocusKeeper — the keyboard stays put when a list changes under it.
 *
 * A re-read may reorder a list, move an item into another group or take it out
 * of a filtered view. React then moves or remounts the item's node, and the
 * browser throws the focus of a moved or removed node to `<body>` (owner rule
 * 2026-11-26: a refresh never loses the focus). The controls a person may hold
 * carry `data-focus-key="<kind>:<id>"` (`focusKeyProps`), and so does the item
 * itself when it is focusable: the keeper remembers the element holding the
 * focus with its key — its own, or the keyed item containing it, for a control
 * of its own such as a row's menu. When the focus falls on `<body>`, it goes
 * back to that element if it is still on screen, else to the control with the
 * same key, else to the control of the same kind now at its place, else to the
 * first of `fallbacks` that takes it. A keyed item that cannot take the focus
 * itself (a card a phone does not focus) hands it to its first control.
 *
 * A dialog or a menu opened from the list holds the focus without ending the
 * mark, and the keeper waits for it: what moves inside it is its own, and when
 * it closes on an opener that is gone (a deleted row), the focus comes back to
 * the list. A focus the person moved elsewhere, or let go of (a click outside),
 * is never taken back.
 *
 * A focus on its way is not lost. Between the `focusout` of the control a Tab
 * or a click leaves and the `focusin` of the one it reaches, the browser shows
 * `<body>` as active, and the microtasks queued meanwhile run right there —
 * React commits a blur handler's update in one. The move the `focusout`
 * announced (`relatedTarget`) is read instead (`focusIsLost`). Measured
 * 2026-11-27: read as lost, each Tab inside a ticket's panel sent the focus
 * back to the board's card, the panel's trap brought it back, and the field's
 * blur wrote the ticket three times.
 *
 * The keeper is called by the component whose render moves the items: the
 * check runs after each of ITS commits, and after any blur while it holds a mark.
 * The region may be committed later than the keeper (a board drawn once loaded):
 * it is followed from the commit that shows it.
 */
import { useEffect, useLayoutEffect, useRef, type MutableRefObject, type RefObject } from 'react';

/** The attribute naming a control the keeper follows, valued by `focusKey`. */
export const FOCUS_KEY_ATTRIBUTE = 'data-focus-key';

/**
 * Layers that take the focus from the list and hand it back when they close. A dialog that says
 * it is not modal (a docked composer) is another place on the page, where the person went.
 */
const HANDING_BACK =
  '[role="dialog"]:not([aria-modal="false"]), [role="alertdialog"], [role="menu"], [role="listbox"]';

/**
 * Where a focus move is going: the `relatedTarget` its `focusout` announced,
 * until its `focusin` lands. A move the page interrupts never lands; it is
 * forgotten after its task.
 */
let movingTo: Element | null = null;

function onMoveOut(event: FocusEvent): void {
  const target = event.relatedTarget instanceof Element ? event.relatedTarget : null;
  movingTo = target;
  if (!target) return;
  setTimeout(() => {
    if (movingTo === target) movingTo = null;
  }, 0);
}

function onMoveIn(): void {
  movingTo = null;
}

/** The listeners a previous load of this module installed (a dev reload), taken off first. */
const TRACKER = Symbol.for('lia.focusMoveTracker');

interface TrackedDocument extends Document {
  [TRACKER]?: { out: (event: FocusEvent) => void; in: () => void };
}

if (typeof document !== 'undefined') {
  // From the import on, capturing on the document: ahead of React's listeners,
  // whose commits may run inside the move, and of every keeper's.
  const tracked: TrackedDocument = document;
  const previous = tracked[TRACKER];
  if (previous) {
    document.removeEventListener('focusout', previous.out, true);
    document.removeEventListener('focusin', previous.in, true);
  }
  document.addEventListener('focusout', onMoveOut, true);
  document.addEventListener('focusin', onMoveIn, true);
  tracked[TRACKER] = { out: onMoveOut, in: onMoveIn };
}

/**
 * A move's target that can still take the focus. One the blur's own commit disabled, hid
 * (`display: none`, `hidden`, `visibility: hidden`) or made inert is given up by the browser, with
 * no `focusin` to follow (measured in Chromium 2026-11-27).
 */
function reachable(target: Element): boolean {
  if (!target.isConnected || target.matches(':disabled') || target.closest('[inert]') !== null) {
    return false;
  }
  return !('checkVisibility' in target) || target.checkVisibility({ visibilityProperty: true });
}

/**
 * @returns Whether the focus is lost: on `<body>`, and on its way nowhere — a
 *   Tab or a click between the control it left and the one it reaches is not,
 *   unless that control can no longer take it (the blur's commit disabled it,
 *   and the browser gave the move up).
 */
export function focusIsLost(): boolean {
  const active = document.activeElement;
  if (active && active !== document.body) return false;
  return !(movingTo && reachable(movingTo));
}

/** The key a list control carries, e.g. `focusKey('toggle', space.id)`. */
export function focusKey(kind: string, id: string): string {
  return `${kind}:${id}`;
}

/** The attribute to spread on a keyed control: `{...focusKeyProps('toggle', id)}`. */
export function focusKeyProps(kind: string, id: string): { [FOCUS_KEY_ATTRIBUTE]: string } {
  return { [FOCUS_KEY_ATTRIBUTE]: focusKey(kind, id) };
}

/** Where the focus was: its control's key, kind, and place among its kind. */
export interface FocusMark {
  key: string;
  kind: string;
  index: number;
}

interface HeldFocus extends FocusMark {
  /** The element itself: a moved node, or a dialog's opener, takes it back first. */
  element: HTMLElement;
  /** The layers opened from the list, or from one of them, still open: the mark waits for all. */
  layers?: readonly Element[];
}

function kindOf(key: string): string {
  const separator = key.indexOf(':');
  return separator < 0 ? key : key.slice(0, separator);
}

/**
 * The control that inherits a lost focus: the same one, else the one of its
 * kind now at its place (the last one when it was past the end), else none.
 *
 * @param mark - Where the focus was.
 * @param keys - The keys of the controls on screen now, in document order.
 * @returns The key to focus, or null when no control of that kind remains.
 */
export function pickKeptFocus(mark: FocusMark, keys: readonly string[]): string | null {
  if (keys.includes(mark.key)) return mark.key;
  const sameKind = keys.filter(key => kindOf(key) === mark.kind);
  return sameKind.length > 0 ? sameKind[Math.min(mark.index, sameKind.length - 1)] : null;
}

function keyedControls(root: HTMLElement): HTMLElement[] {
  return Array.from(root.querySelectorAll<HTMLElement>(`[${FOCUS_KEY_ATTRIBUTE}]`));
}

function keyOf(control: Element): string {
  return control.getAttribute(FOCUS_KEY_ATTRIBUTE) ?? '';
}

function holdOf(root: HTMLElement, target: EventTarget | null): HeldFocus | null {
  if (!(target instanceof HTMLElement)) return null;
  const holder = target.closest(`[${FOCUS_KEY_ATTRIBUTE}]`);
  if (!holder || !root.contains(holder)) return null;
  const key = keyOf(holder);
  if (!key) return null;
  const kind = kindOf(key);
  const index = keyedControls(root)
    .map(keyOf)
    .filter(candidate => kindOf(candidate) === kind)
    .indexOf(key);
  return { key, kind, index: Math.max(0, index), element: target };
}

/**
 * The mark while a layer holds the focus; none where the person took it elsewhere.
 *
 * @param mark - Where the focus was in the list.
 * @param holder - What holds the focus now, outside the list.
 */
function parked(mark: HeldFocus, holder: Element): HeldFocus | null {
  const layer = holder.closest(HANDING_BACK);
  if (!layer) return null;
  // A layer opened from a layer (a confirmation over a ticket): the outer one, still open, is
  // waited for too — it gives the focus back to its own opener when the inner one closes.
  const open = (mark.layers ?? []).filter(known => known.isConnected && known !== layer);
  return { ...mark, layers: [...open, layer] };
}

/** A parked mark still waits: one of its layers is open. */
function waiting(mark: HeldFocus): boolean {
  return (mark.layers ?? []).some(layer => layer.isConnected);
}

/** What may take the focus inside a keyed item that cannot take it itself. */
const FOCUSABLE =
  'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

/** Inputs nobody types in: a focus there opens no keyboard. */
const UNTYPED_INPUTS: ReadonlySet<string> = new Set([
  'button',
  'checkbox',
  'color',
  'file',
  'hidden',
  'image',
  'radio',
  'range',
  'reset',
  'submit',
]);

/** A field where typing begins: on a phone, its focus raises the keyboard. */
function takesTyping(element: HTMLElement): boolean {
  if (element instanceof HTMLTextAreaElement) return true;
  if (element instanceof HTMLInputElement) return !UNTYPED_INPUTS.has(element.type);
  return (
    element.isContentEditable || element.matches('[contenteditable=""], [contenteditable="true"]')
  );
}

export interface FocusIntoOptions {
  /**
   * A field where typing begins may take it: true for the control the person
   * held or asked for, false for one the page chooses for them (a hand-off, a
   * fallback), which never raises a phone's keyboard unasked.
   */
  fields?: boolean;
  /**
   * Only a control after this node, never inside it: what replaced a control
   * is drawn where it stood, after what preceded it.
   */
  after?: Node;
}

/** `element` comes after `node` in the page, and is not inside it. */
function follows(node: Node, element: Element): boolean {
  const position = node.compareDocumentPosition(element);
  return (
    (position & Node.DOCUMENT_POSITION_FOLLOWING) !== 0 &&
    (position & Node.DOCUMENT_POSITION_CONTAINED_BY) === 0
  );
}

/**
 * A radio Tab passes over: another radio of its group is the checked one, where Tab stops — a
 * focus on this one would have Space choose it, an arrow move the choice.
 */
function passedOver(element: HTMLElement): boolean {
  if (!(element instanceof HTMLInputElement) || element.type !== 'radio') return false;
  if (element.checked || !element.name) return false;
  const scope = element.form ?? element.ownerDocument;
  return Array.from(scope.querySelectorAll<HTMLInputElement>('input[type="radio"]')).some(
    radio => radio.name === element.name && radio.form === element.form && radio.checked
  );
}

/**
 * Focus a candidate, or the first control inside it (a card a phone does not focus).
 *
 * @param candidate - The element, or the region, to give the focus to.
 * @param options - See `FocusIntoOptions`.
 * @returns Whether the focus is now on it or inside it.
 */
export function focusInto(
  candidate: HTMLElement,
  { fields = true, after }: FocusIntoOptions = {}
): boolean {
  const may = (element: HTMLElement) =>
    (fields || !takesTyping(element)) &&
    (!after || follows(after, element)) &&
    !passedOver(element);
  if (may(candidate)) {
    candidate.focus({ preventScroll: true });
    if (document.activeElement === candidate) return true;
  }
  // The first control that really takes it: one hidden at this width (a phone's
  // menu, a desktop's icons) refuses the focus and the next one is asked.
  for (const inner of candidate.querySelectorAll<HTMLElement>(FOCUSABLE)) {
    if (!may(inner)) continue;
    inner.focus({ preventScroll: true });
    if (document.activeElement === inner) return true;
  }
  return false;
}

type Fallbacks = (() => readonly (HTMLElement | null | undefined)[]) | undefined;

/**
 * The mark whose focus may be given back now: the focus is lost, and no layer
 * opened from the list holds it — an open layer moves its own focus (a trap
 * brings it back, a removed control hands it to the layer).
 */
function markToRestore(lost: HeldFocus | null): HeldFocus | null {
  if (!lost || !focusIsLost()) return null;
  return waiting(lost) ? null : lost;
}

type Candidate = HTMLElement | null | undefined;

/**
 * Where a lost focus may go: first the control the person held, as it is (a
 * field included); then the keeper's choices — the control now at its place, a
 * fallback — never a field, where typing would land unasked.
 */
function restoreCandidates(
  root: HTMLElement,
  lost: HeldFocus,
  fallbacks: Fallbacks
): { same: Candidate[]; chosen: Candidate[] } {
  const controls = keyedControls(root);
  const key = pickKeptFocus(lost, controls.map(keyOf));
  // Every control with a key: a copy hidden at this width cannot take it.
  const keyed = (wanted: string | null) =>
    wanted ? controls.filter(control => keyOf(control) === wanted) : [];
  const own = key === lost.key;
  const element = lost.element.isConnected && root.contains(lost.element) ? lost.element : null;
  const holders = keyed(own ? key : null);
  return {
    same: [element, ...holders.map(holder => sameControlIn(holder, lost.element)), ...holders],
    chosen: [...keyed(own ? null : key), ...(fallbacks?.() ?? [])],
  };
}

/** What names a control within its card, across a remount: its name, its label, its id. */
function nameOf(control: Element): string | null {
  return (
    control.getAttribute('name') ??
    control.getAttribute('aria-label') ??
    control.getAttribute('id') ??
    null
  );
}

/**
 * The control of a remounted card the person held: the one of the same name (a card holding two
 * fields gives back the second one to whoever typed in it), else none.
 */
function sameControlIn(holder: HTMLElement, lost: HTMLElement): HTMLElement | null {
  const name = holder === lost ? null : nameOf(lost);
  if (!name) return null;
  for (const control of holder.querySelectorAll<HTMLElement>(FOCUSABLE)) {
    if (control.tagName === lost.tagName && nameOf(control) === name) return control;
  }
  return null;
}

/** Give a lost focus back to what was held, else its key, its place, a fallback. */
function restoreFocus(
  root: HTMLElement | null,
  held: MutableRefObject<HeldFocus | null>,
  fallbacks: Fallbacks
): void {
  const lost = markToRestore(held.current);
  if (!root || !lost) return;
  const { same, chosen } = restoreCandidates(root, lost, fallbacks);
  // The target's own focusin holds it again when it lies in the list.
  held.current = null;
  // A field only for the person who was typing in one: a keyed card gives the rest of them its
  // first control that takes no typing.
  const fields = takesTyping(lost.element);
  if (same.some(candidate => candidate && focusInto(candidate, { fields }))) return;
  chosen.some(candidate => candidate && focusInto(candidate, { fields: false }));
}

/** Follow the focus inside `root`; returns what stops following it. */
function follow(
  root: HTMLElement,
  held: MutableRefObject<HeldFocus | null>,
  fallbacks: MutableRefObject<Fallbacks>
): () => void {
  const onFocusIn = (event: FocusEvent) => {
    held.current = holdOf(root, event.target);
  };
  const onFocusOut = (event: FocusEvent) => {
    const mark = held.current;
    if (!mark) return;
    const next = event.relatedTarget;
    if (next instanceof Element) {
      // On its way: into the list (its focusin holds it again), into a layer
      // that hands it back (the mark waits for it), or where the person took it.
      if (!root.contains(next)) held.current = parked(mark, next);
      return;
    }
    const left = event.target;
    // On its way nowhere: decided once the commit that may have moved or
    // removed it is over — a browser blurs a removed node while it is still
    // attached.
    queueMicrotask(() => {
      const active = document.activeElement;
      if (active && active !== document.body) {
        // Taken meanwhile: in the list its focusin decided; elsewhere, as above.
        if (held.current && !root.contains(active)) held.current = parked(held.current, active);
        return;
      }
      if (!focusIsLost()) return;
      // Still on screen yet unfocused: the person let it go (a click outside) — in the list,
      // or in a layer opened from it, which then closes with nothing to give back.
      const inLayer = held.current?.layers?.some(
        layer => left instanceof Node && layer.contains(left)
      );
      if (left instanceof Node && left.isConnected && (root.contains(left) || inLayer)) {
        held.current = null;
        return;
      }
      restoreFocus(root, held, fallbacks.current);
    });
  };
  root.addEventListener('focusin', onFocusIn);
  // A dialog's or a menu's blur happens outside the list: listen to them all.
  document.addEventListener('focusout', onFocusOut, true);
  return () => {
    root.removeEventListener('focusin', onFocusIn);
    document.removeEventListener('focusout', onFocusOut, true);
  };
}

export interface FocusKeeperOptions {
  /**
   * Where the focus goes when no control of the lost one's kind remains, in
   * order: the first that really takes it wins (one folded away on a phone
   * cannot).
   */
  fallbacks?: () => readonly (HTMLElement | null | undefined)[];
}

/**
 * @param container - The region whose keyed controls keep the focus.
 * @param options - See `FocusKeeperOptions`.
 */
export function useFocusKeeper(
  container: RefObject<HTMLElement | null>,
  { fallbacks }: FocusKeeperOptions = {}
): void {
  const held = useRef<HeldFocus | null>(null);
  const fallbacksRef = useRef<Fallbacks>(fallbacks);
  // Who is listened to: the region's NODE, which a first load or a remount may
  // only commit later than the keeper's first render.
  const following = useRef<{ root: HTMLElement; stop: () => void } | null>(null);

  useLayoutEffect(() => {
    fallbacksRef.current = fallbacks;
    const root = container.current;
    if (following.current?.root === root) return;
    following.current?.stop();
    following.current = root ? { root, stop: follow(root, held, fallbacksRef) } : null;
  });
  useEffect(
    () => () => {
      following.current?.stop();
      following.current = null;
    },
    []
  );

  // After every commit of the owner: a node it moved or removed may have left
  // the focus on <body>, before any focusout could be decided.
  useLayoutEffect(() => {
    restoreFocus(container.current, held, fallbacksRef.current);
  });
}
