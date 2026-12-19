// THROWAWAY PROBE (agenda weather, 2026-11-26): measures each band cell and weather line.
import { test, waitForHydration } from '../fixtures';
import { appConfig } from '../fixtures/dashboard-shell';
import { E2E_NOW } from '../fixtures/clock';

const TODAY = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Europe/Paris',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
}).format(E2E_NOW);

function shifted(days: number): string {
  const day = new Date(`${TODAY}T12:00:00Z`);
  day.setUTCDate(day.getUTCDate() + days);
  return day.toISOString().slice(0, 10);
}

test('probe', async ({ page, authenticate, mockApi }) => {
  await page.setViewportSize({ width: 390, height: 900 });
  await authenticate({ timezone: 'Europe/Paris' });
  await mockApi([
    {
      url: '**/api/v1/config',
      json: {
        ...appConfig,
        features: { ...appConfig.features, workbench_enabled: true },
        capabilities: { workbench: { enabled: true, family: 'work' } },
      },
    },
    {
      url: '**/api/v1/workbench',
      json: {
        tools: [
          {
            tool: 'calendar',
            state: 'ready',
            provider: 'google_calendar',
            features: [],
            bounds: {},
          },
        ],
        limits: { page_size: 25, calendar_window_max_events: 500 },
      },
    },
    { url: '**/api/v1/workbench/calendar/calendars', json: { calendars: [] } },
    {
      url: '**/api/v1/briefing/weather/days',
      json: {
        status: 'ok',
        error_code: null,
        generated_at: '2026-11-26T05:00:00Z',
        data: {
          place: { name: 'Annecy', source: 'home' },
          days: Array.from({ length: 10 }, (_, offset) => ({
            date_iso: shifted(offset),
            temp_min_c: offset === 1 ? -15.4 : offset === 2 ? -12.4 : 3.4,
            temp_max_c: offset === 1 ? -10.2 : offset === 2 ? -2.6 : 7.6,
            condition_code: 'Rain',
            description: 'Showers',
            precipitation_percent: offset === 1 ? 100 : 60,
            thunderstorm_percent: null,
            sunrise_local: null,
            sunset_local: null,
          })),
        },
      },
    },
  ]);
  await page.goto(`/en/dashboard/tools/calendar?view=week&day=${TODAY}`);
  await waitForHydration(page, 'button');
  await page.waitForSelector('[title^="Annecy"]');
  if (process.env.PROBE_TIGHTER) {
    await page.addStyleTag({
      content:
        '[title^="Annecy"]{letter-spacing:-0.05em !important}[title^="Annecy"] .font-semibold{margin-left:1px !important}',
    });
  }
  const report = await page.evaluate(() => {
    const band = document.querySelector('.sticky > .grid.border-b');
    if (!band) return 'no band';
    return [...band.querySelectorAll(':scope > div')].map(cell => {
      const line = cell.querySelector('[title^="Annecy"]') as HTMLElement | null;
      const box = cell.getBoundingClientRect();
      if (!line) return `cell w=${box.width.toFixed(1)} h=${box.height.toFixed(1)} (no line)`;
      const style = getComputedStyle(line);
      const parts = [...line.children].map(child => {
        const rect = child.getBoundingClientRect();
        return `${child.tagName.toLowerCase()}:${rect.width.toFixed(1)}@${rect.top.toFixed(0)}`;
      });
      return `cell w=${box.width.toFixed(1)} h=${box.height.toFixed(1)} line w=${line.getBoundingClientRect().width.toFixed(1)} font=${style.fontSize} parts=${parts.join(' ')} ctype=${getComputedStyle(cell).containerType}`;
    });
  });
  console.log(JSON.stringify(report, null, 1));
});
