import { Check } from '@/lib/icons';
import { MonochromeIcons } from '@/lib/icon-style-context';
import { cn } from '@/lib/utils';

/** A quiet progress landmark shared by preparation, activity and reflection. */
export function JourneySteps({
  label,
  steps,
  current,
}: {
  label: string;
  steps: readonly [string, string, string];
  current: 0 | 1 | 2;
}) {
  return (
    <ol className="grid grid-cols-3 gap-3 rounded-lg border bg-card px-4 py-3" aria-label={label}>
      {steps.map((step, index) => (
        <li
          key={index}
          aria-current={index === current ? 'step' : undefined}
          className={cn(
            'flex min-w-0 flex-col items-center gap-1.5 text-center text-xs sm:flex-row sm:gap-2 sm:text-left sm:text-sm',
            index === current ? 'font-semibold text-primary' : 'text-muted-foreground'
          )}
        >
          <span
            aria-hidden="true"
            className={cn(
              'flex size-6 shrink-0 items-center justify-center rounded-full text-xs tabular-nums',
              index === current ? 'bg-primary text-primary-foreground' : 'bg-muted'
            )}
          >
            <MonochromeIcons>
              {index < current ? <Check className="size-3.5" /> : index + 1}
            </MonochromeIcons>
          </span>
          <span className="min-w-0 break-words">{step}</span>
        </li>
      ))}
    </ol>
  );
}
