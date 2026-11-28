/**
 * How each category of the inbox analysis is drawn: an icon, a word, a tone — never the colour
 * alone (mock-ups v12). The tones are the state tokens and the neutral ones, never a raw hue:
 * what presses reads in the state colours (urgent the destructive, an action the warning, an
 * important mail the theme), the rest in the text and muted inks; a tint stays at the soft
 * buttons' measured /15 so the words keep their contrast on it.
 */
import { CircleAlert, Info, Megaphone, Receipt, Siren, Zap, type LucideIcon } from '@/lib/icons';
import type { MailCategory } from '@/types/mail-analysis';

export interface CategoryLook {
  icon: LucideIcon;
  /** The ink of the word and the icon. */
  ink: string;
  /** The tile behind an icon, and a count's chip. */
  tile: string;
}

export const CATEGORY_LOOK: Readonly<Record<MailCategory, CategoryLook>> = {
  urgent: {
    icon: Siren,
    ink: 'text-destructive',
    tile: 'border-destructive/25 bg-destructive/15 text-destructive',
  },
  action: {
    icon: Zap,
    ink: 'text-warning',
    tile: 'border-warning/25 bg-warning/15 text-warning',
  },
  important: {
    icon: CircleAlert,
    ink: 'text-primary',
    tile: 'border-primary/25 bg-primary/15 text-primary',
  },
  information: {
    icon: Info,
    ink: 'text-foreground',
    tile: 'border-border bg-background text-foreground',
  },
  billing: {
    icon: Receipt,
    ink: 'text-foreground',
    tile: 'border-border bg-background text-foreground',
  },
  noise: {
    icon: Megaphone,
    ink: 'text-muted-foreground',
    tile: 'border-border bg-muted text-muted-foreground',
  },
};
