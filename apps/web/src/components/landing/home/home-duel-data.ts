/**
 * The home page's duel: six questions a visitor asks before choosing, LIA's answers and five
 * contenders' (their words in `landing.home.duel.answers.<id>.<question>`), and where each
 * contender's answers come from — their own pages, read on `HOME_DUEL_READ_ON`. A contender's
 * fact is corrected in all six languages and its reading day moved with it.
 *
 * Imports nothing from the comparison on purpose: the duel's client island reads this module,
 * and the comparison's data carries the keys of a translation subtree the home page does not
 * ship to the browser. The server section checks the ids against the comparison's.
 */

/** The day the contenders' pages were read. */
export const HOME_DUEL_READ_ON = '2026-12-19';

export const DUEL_QUESTIONS = ['where', 'model', 'memory', 'price', 'family', 'skills'] as const;
export type DuelQuestion = (typeof DUEL_QUESTIONS)[number];

/** The contenders, in the comparison's order, OpenClaw first. */
export const DUEL_CONTENDERS = ['openclaw', 'hermes', 'muse', 'dots', 'duet'] as const;
export type DuelContender = (typeof DUEL_CONTENDERS)[number];

/** Each contender's product name (a brand, never translated). */
export const DUEL_NAMES: Record<DuelContender, string> = {
  openclaw: 'OpenClaw',
  hermes: 'Hermes Agent',
  muse: 'Meta Muse',
  dots: 'OpenAI dots',
  duet: 'Claude Duet',
};

/** The pages each contender's answers were read from. */
export const DUEL_SOURCES: Record<DuelContender, readonly string[]> = {
  openclaw: ['https://docs.openclaw.ai/', 'https://docs.openclaw.ai/concepts/memory'],
  hermes: ['https://hermesagent.com/', 'https://hermesagent.com/compare'],
  muse: [
    'https://about.fb.com/news/2026/09/introducing-muse-personal-ai-agent/',
    'https://muse.ai/blog/how-we-designed-muse',
  ],
  dots: ['https://openai.com/index/introducing-dots/', 'https://chatgpt.com/features/dots'],
  duet: ['https://claude.com/product/claude-duet'],
};
