'use client';

/**
 * « Ta première demande » — the tour ends on a sentence ready to send, and on
 * where to learn more.
 *
 * The sentences are the chat's own starters (`lib/chat-starters.ts`); the one
 * chosen is held by the tour, whose last button writes it in the chat, never
 * sent. What comes next is the home page's own list, read by its own rules
 * (`StarterChecklistCard`): named by its title, with its first steps, and not at
 * all for an account that no longer has it. The guide and the help page are left
 * for through the tour's one way out (`leave`), which records the end of the
 * tour before it navigates: they are buttons, since a link opened in another
 * tab would skip that record.
 */
import {
  checklistFlags,
  shouldRenderChecklist,
  visibleChecklistItems,
  type ChecklistItemId,
  type ChecklistState,
} from '@/components/dashboard/StarterChecklistCard';
import { Button } from '@/components/ui/button';
import { OptionCard } from '@/components/ui/option-card';
import { CHAT_STARTER_IDS, starterTextKey } from '@/lib/chat-starters';
import {
  BookOpen,
  ChevronRight,
  Circle,
  HelpCircle,
  ListChecks,
  MessageSquare,
  type LucideIcon,
} from '@/lib/icons';
import { GUIDE_FIRST_STEPS_ANCHOR, guideHomeHref, helpHref } from '@/lib/user-guide/links';

import { useTour } from '../tour-context';
import { useTourText } from '../tour-text';
import { TourStepLayout } from '../TourStepLayout';

/** How many steps of the list the tour names: enough to say what it is, not the list itself. */
const NEXT_STEPS_SHOWN = 3;

/**
 * The first steps of the home page's list, for an account that still has it.
 *
 * The personality is left out: the person chose it two steps ago, and the list will show it
 * done.
 */
function useNextSteps(): readonly ChecklistItemId[] | null {
  const { offer } = useTour();
  const state = (offer.user?.onboarding_checklist ?? null) as ChecklistState | null;
  if (!shouldRenderChecklist(state)) return null;
  return visibleChecklistItems(checklistFlags(offer.config))
    .filter(id => id !== 'personality')
    .slice(0, NEXT_STEPS_SHOWN);
}

/** What the home page holds for afterwards: its list's title, and its first steps. */
function NextSteps() {
  const { narrow } = useTour();
  const { say } = useTourText();
  const steps = useNextSteps();
  if (steps === null) return null;
  return (
    <div className="tour-next">
      <p className="tour-next-title">
        <ListChecks className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
        {say('onboarding.start.next', { list: say('dashboard.checklist.title') })}
      </p>
      {/* On a narrow frame the list is named, and read on the home page. */}
      {narrow ? null : (
        <ul className="tour-next-steps">
          {steps.map(id => (
            <li key={id}>
              <Circle aria-hidden="true" />
              {say(`dashboard.checklist.items.${id}`)}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** A way out of the tour towards what teaches more: a button of the tour's busy group. */
function Door({
  id,
  icon: Icon,
  title,
  text,
  href,
}: {
  id: 'guide' | 'help';
  icon: LucideIcon;
  /** The name the application gives the place. */
  title: string;
  /** What it holds. */
  text: string;
  href: string;
}) {
  const { press, leave } = useTour();
  return (
    <Button
      variant="outline"
      // A button that holds two lines: as tall as its words, which start on its left.
      className="h-auto min-h-14 w-full justify-start gap-3 whitespace-normal px-3 py-2.5"
      {...press(id, () => leave(href))}
    >
      <span className="tour-tile-icon" aria-hidden="true">
        <Icon />
      </span>
      <span className="min-w-0 flex-1 text-left">
        <strong className="block text-sm font-semibold">{title}</strong>
        {/* A space between the two: read as one name, they would be glued together. */}{' '}
        <span className="tour-door-text">{text}</span>
      </span>
      <ChevronRight className="shrink-0 text-muted-foreground" aria-hidden="true" />
    </Button>
  );
}

export function StartStep() {
  const { lng, starter, setStarter } = useTour();
  const { say } = useTourText();
  return (
    <TourStepLayout
      line={say('onboarding.start.line')}
      expression="excited"
      title={say('onboarding.start.title')}
      lede={say('onboarding.start.lede')}
      stageLabel={say('onboarding.start.stage_label')}
      stage={
        <div className="tour-start">
          <div className="tour-starters">
            {CHAT_STARTER_IDS.map(id => (
              <OptionCard
                key={id}
                surface="primary"
                selected={starter === id}
                icon={<MessageSquare />}
                title={say(starterTextKey(id))}
                onClick={() => setStarter(id)}
              />
            ))}
          </div>
          <NextSteps />
        </div>
      }
    >
      <div className="tour-doors-out">
        {/* The guide's name is the title of its own pages, whose words this page's catalogue
            does not hold: the tour's copy is held equal to it in every language by its test. */}
        <Door
          id="guide"
          icon={BookOpen}
          title={say('onboarding.start.guide')}
          text={say('onboarding.start.guide_text')}
          href={guideHomeHref(lng, GUIDE_FIRST_STEPS_ANCHOR)}
        />
        <Door
          id="help"
          icon={HelpCircle}
          title={say('navigation.faq')}
          text={say('onboarding.start.help_text')}
          href={helpHref(lng)}
        />
      </div>
    </TourStepLayout>
  );
}
