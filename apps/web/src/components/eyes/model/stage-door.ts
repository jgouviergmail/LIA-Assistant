/**
 * What the page remembers of its floating companion from one mount to the next. Every page
 * navigation unmounts it, and coming back from another page is no entrance; being chosen, or
 * unfolded from its dot, is one.
 */

/** How it begins: it comes in from the side, it notices the person, or it simply is there. */
export type Welcome = 'arrives' | 'greets' | 'stays';

let onStage: string | null = null,
  greeted = false,
  folded = false;

/** How the companion of this name begins now. Reading it changes nothing. */
export function welcomeOf(name: string): Welcome {
  if (onStage !== null && (onStage !== name || folded)) return 'arrives';
  return greeted ? 'stays' : 'greets';
}

/** It is there for good: its welcome was played, or had no reason to be. */
export function settledIn(name: string) {
  onStage = name;
  greeted = true;
  folded = false;
}

/** It leaves the page, folded into its dot or with the page itself. */
export function leaves(intoItsDot: boolean) {
  folded ||= intoItsDot;
}

/** A page that has never shown one. */
export function forgetStageDoor() {
  onStage = null;
  greeted = folded = false;
}
