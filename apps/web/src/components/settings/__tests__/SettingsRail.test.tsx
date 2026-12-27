/**
 * SettingsRail — the master-detail navigation.
 *
 * A `<nav>` of real buttons under bands that fold: every group is folded on
 * arrival, a press on its band shows its sections, and the group of the section
 * shown in the pane unfolds by itself. The active section is stated with
 * `aria-current`; tabs and groups are visual structure. What the rail LISTS is
 * the shell model's business (tested in `settings-shell-model.test.ts`); here we
 * hold the interaction contract and that the rail renders what the model says —
 * admin entries included for a superuser, excluded otherwise.
 *
 * jsdom draws no fold: a row inside a closed `<details>` is still in its tree. So
 * a row is asked of the DOM (`hidden: true`) and its VISIBILITY of jest-dom, which
 * reads a closed `<details>` as a browser draws it. The keyboard on a band (Enter
 * or Space on a `<summary>`) is the platform's, and is played in a real browser:
 * `e2e/smoke/settings-rail.spec.ts`.
 */

import { describe, expect, it, vi } from 'vitest';

import { renderWithProviders, screen, waitFor, within } from '@/__tests__/test-utils';
import { DEFAULT_ICON_STYLE } from '@/lib/icon-style';
import { SETTINGS_GROUP_TONES } from '@/lib/settings-group-tones';
import { buildSettingsShellModel } from '@/lib/settings-shell-model';
import { SETTINGS_SEARCH_META } from '@/lib/settings-search';
import type { SettingsGroupKey, SettingsSearchAvailability } from '@/lib/settings-search';
import type { SettingsSectionToken } from '@/lib/settings-sections';

import { SettingsRail } from '../SettingsRail';

const AVAILABLE: SettingsSearchAvailability = {
  isSuperuser: false,
  openLoopsEnabled: true,
  habitsEnabled: true,
  weatherAlertsEnabled: true,
  mailAnalysisEnabled: true,
  peersEnabled: true,
  sandboxEgressEnabled: true,
  externalAccessEnabled: true,
  externalAudioAccessEnabled: true,
  browserEnabled: true,
  liveEnabled: true,
  radioEnabled: true,
  mediaEnabled: true,
  feedEnabled: true,
  newsEnabled: true,
  channelsEnabled: true,
  psycheEnabled: true,
  journalsEnabled: true,
  skillsEnabled: true,
  mcpEnabled: true,
  ragSpacesEnabled: true,
  imageGenerationEnabled: true,
  telephonyEnabled: true,
  residentEnabled: true,
  hapticsSupported: true,
  debugUserAccess: true,
  livedIn: true,
};

function renderRail({
  availability = AVAILABLE,
  activeToken = null as SettingsSectionToken | null,
} = {}) {
  const onSelect = vi.fn();
  // A model rebuilt at every render, as a page that did not memoize it would hand it: what
  // the rail remembers must never rest on the identity of the array it was given.
  const rail = (shown: SettingsSearchAvailability, token: SettingsSectionToken | null) => (
    <SettingsRail
      lng="en"
      model={buildSettingsShellModel(shown)}
      activeToken={token}
      onSelect={onSelect}
    />
  );
  const view = renderWithProviders(rail(availability, activeToken));
  return {
    ...view,
    onSelect,
    /** The same rail with another section in the pane, or another model. */
    show: (token: SettingsSectionToken | null, shown: SettingsSearchAvailability = availability) =>
      view.rerender(rail(shown, token)),
  };
}

/** A row of the rail, folded or not (see the header: jsdom draws no fold). */
const row = (title: RegExp) => screen.getByRole('button', { name: title, hidden: true });
/** The band a group folds under: the `<summary>` its label stands in. */
function bandOf(label: HTMLElement): HTMLElement {
  const summary = label.closest('summary');
  if (!summary) throw new Error('a group label stands in the band that folds its group');
  return summary;
}
const band = (group: SettingsGroupKey) => bandOf(screen.getByText(`settings.groups.${group}`));
const chevronOf = (group: SettingsGroupKey) => band(group).querySelector('svg');

const LANGUAGE = /settings\.language\.title/;
const THEME = /settings\.theme\.title/;
const FONT = /settings\.font\.title/;
const NOTIFICATIONS = /settings\.notifications\.title/;
const SECURITY = /settings\.security\.auth\.title/;
const JOURNALS = /journals\.title/;

describe('SettingsRail', () => {
  it('is a labelled navigation landmark naming every tab and every group', () => {
    renderRail();
    const nav = screen.getByRole('navigation', { name: 'settings.shell.nav_label' });
    const model = buildSettingsShellModel(AVAILABLE);
    expect(model.length).toBeGreaterThan(0);

    for (const tab of model) {
      expect(within(nav).getByText(`settings.tabs.${tab.tab}`)).toBeVisible();
      for (const group of tab.groups) {
        expect(within(nav).getByText(`settings.groups.${group.key}`)).toBeVisible();
      }
    }
  });

  it('lists the administration entries for a superuser only', () => {
    renderRail();
    expect(
      screen.queryByRole('button', { name: /settings\.admin\.users\.title/, hidden: true })
    ).not.toBeInTheDocument();

    renderRail({ availability: { ...AVAILABLE, isSuperuser: true } });
    expect(row(/settings\.admin\.users\.title/)).toBeInTheDocument();
    expect(screen.getByText('settings.tabs.administration')).toBeInTheDocument();
  });

  it('states the active section with aria-current and nothing else', () => {
    renderRail({ activeToken: 'theme' });
    expect(row(THEME)).toHaveAttribute('aria-current', 'true');
    expect(row(LANGUAGE)).not.toHaveAttribute('aria-current');
  });

  it('reports a pick to the caller', async () => {
    const { user, onSelect } = renderRail();
    await user.click(band('personalization'));
    await user.click(screen.getByRole('button', { name: THEME }));
    expect(onSelect).toHaveBeenCalledWith('theme');
  });

  /**
   * Owner request 2026-12-23: the groups fold, and fold CLOSED. Fifty rows under twelve bands
   * is a wall where the rail is the whole settings list (a phone); the reader lands on the
   * bands and opens the one they came for. A fold never hides « you are here »: the group of
   * the section shown in the pane unfolds itself, and the reader stays free to fold it back.
   */
  describe('folded groups', () => {
    it('folds every group on arrival: the bands show, no section does', () => {
      renderRail();
      const groups = screen.getAllByRole('group');
      expect(groups).toHaveLength(buildSettingsShellModel(AVAILABLE).flatMap(t => t.groups).length);

      for (const group of groups) expect(group).not.toHaveAttribute('open');
      expect(row(LANGUAGE)).not.toBeVisible();
      expect(row(SECURITY)).not.toBeVisible();
      expect(row(/memories\.settings\.title/)).not.toBeVisible();
    });

    it('shows the sections of a group once its band is pressed, and of that group alone', async () => {
      const { user } = renderRail();

      await user.click(band('personalization'));

      expect(row(THEME)).toBeVisible();
      expect(row(LANGUAGE)).toBeVisible();
      expect(row(NOTIFICATIONS)).not.toBeVisible();
      // The chevron follows what the rail KNOWS to be open, not only what the browser drew.
      await waitFor(() => expect(chevronOf('personalization')).toHaveClass('rotate-90'));
      expect(chevronOf('notifications_communication')).not.toHaveClass('rotate-90');
    });

    it('folds a group back on a second press', async () => {
      const { user } = renderRail();

      await user.click(band('personalization'));
      await waitFor(() => expect(chevronOf('personalization')).toHaveClass('rotate-90'));
      await user.click(band('personalization'));

      expect(row(THEME)).not.toBeVisible();
      await waitFor(() => expect(chevronOf('personalization')).not.toHaveClass('rotate-90'));
    });

    it('unfolds the group of the section shown in the pane, and no other', () => {
      renderRail({ activeToken: 'notifications' });

      expect(row(NOTIFICATIONS)).toBeVisible();
      expect(chevronOf('notifications_communication')).toHaveClass('rotate-90');
      expect(row(THEME)).not.toBeVisible();
      expect(row(SECURITY)).not.toBeVisible();
    });

    it('unfolds the group of a section opened from elsewhere, and keeps what the reader opened', async () => {
      // A card of the overview, a search pick, a link: the pane changes without a press here.
      const { user, show } = renderRail();
      await user.click(band('security'));
      await waitFor(() => expect(chevronOf('security')).toHaveClass('rotate-90'));

      show('notifications');

      expect(row(NOTIFICATIONS)).toBeVisible();
      expect(row(NOTIFICATIONS)).toHaveAttribute('aria-current', 'true');
      expect(row(SECURITY)).toBeVisible();
      expect(row(THEME)).not.toBeVisible();
    });

    it('leaves the group of the open section folded once the reader folded it', async () => {
      const { user, show } = renderRail({ activeToken: 'theme' });
      expect(row(THEME)).toBeVisible();

      await user.click(band('personalization'));
      await waitFor(() => expect(chevronOf('personalization')).not.toHaveClass('rotate-90'));
      expect(row(THEME)).not.toBeVisible();

      // Anything that draws the rail again (a model refreshed, a parent's state) with the
      // SAME section in the pane: the reader's fold holds.
      show('theme');
      expect(row(THEME)).not.toBeVisible();
      expect(chevronOf('personalization')).not.toHaveClass('rotate-90');
    });

    it('unfolds it again when another of its sections is opened', async () => {
      const { user, show } = renderRail({ activeToken: 'theme' });
      await user.click(band('personalization'));
      await waitFor(() => expect(chevronOf('personalization')).not.toHaveClass('rotate-90'));

      show('font');

      expect(row(FONT)).toBeVisible();
      expect(row(FONT)).toHaveAttribute('aria-current', 'true');
    });

    it('unfolds the group of a section left then opened again', async () => {
      const { user, show } = renderRail({ activeToken: 'theme' });
      await user.click(band('personalization'));
      await waitFor(() => expect(chevronOf('personalization')).not.toHaveClass('rotate-90'));

      show(null);
      expect(row(THEME)).not.toBeVisible();
      show('theme');

      expect(row(THEME)).toBeVisible();
    });

    it('follows a group the browser opened by itself', async () => {
      // A folded group keeps its rows in the document so that a browser's text search can
      // reach a section by its name: an engine that reveals a closed `<details>` on a match
      // then opens it itself, with no press on the band. The rail learns it from the toggle,
      // turns the chevron, and from then on counts the group as open like any other.
      const { user, show } = renderRail();
      const group = band('security').parentElement;
      if (!(group instanceof HTMLDetailsElement)) throw new Error('a band stands in its fold');

      group.open = true;

      await waitFor(() => expect(chevronOf('security')).toHaveClass('rotate-90'));
      show('notifications');
      expect(row(SECURITY)).toBeVisible();
      // One press folds it back: the rail did not hold it for folded and unfold it again.
      await user.click(band('security'));
      await waitFor(() => expect(chevronOf('security')).not.toHaveClass('rotate-90'));
      expect(row(SECURITY)).not.toBeVisible();
    });

    it('unfolds the group once the rail lists the section', () => {
      // `/config` answers after the first paint: until then a gated section is not listed,
      // though the pane already names it (a deep link). Its group opens when it appears.
      const { show } = renderRail({
        availability: { ...AVAILABLE, journalsEnabled: false },
        activeToken: 'journals',
      });
      expect(screen.queryByRole('button', { name: JOURNALS, hidden: true })).toBeNull();
      for (const group of screen.getAllByRole('group')) expect(group).not.toHaveAttribute('open');

      show('journals', AVAILABLE);

      expect(row(JOURNALS)).toBeVisible();
      expect(row(JOURNALS)).toHaveAttribute('aria-current', 'true');
    });
  });

  /**
   * The rail carries the same tones — and below `lg` it IS the settings list,
   * so this is the only version of it a phone ever shows.
   */
  describe('group tones', () => {
    const glyphOf = (rowButton: HTMLElement) => rowButton.querySelector('svg');

    it('paints an inactive row with the tone of its group', () => {
      renderRail();
      const tone = SETTINGS_GROUP_TONES[SETTINGS_SEARCH_META['theme'].group];

      expect(glyphOf(row(THEME))).toHaveClass(tone.glyph);
    });

    it('keeps the accent on the CURRENT row, so "you are here" never rests on a hue', () => {
      // Twelve tones sit in this column; if the open section were just a
      // thirteenth colour, the one piece of state here would be the hardest
      // thing to find. The row keeps the accent ink, background and weight.
      renderRail({ activeToken: 'theme' });
      const tone = SETTINGS_GROUP_TONES[SETTINGS_SEARCH_META['theme'].group];

      expect(glyphOf(row(THEME))).toHaveClass('text-primary');
      expect(glyphOf(row(THEME))).not.toHaveClass(tone.glyph);
    });
  });

  /**
   * Owner request 2026-12-11: the two heading levels of the rail (a tab title, a group
   * subtitle) were barely visible and barely told apart, so each stands on a low-opacity band
   * at EVERY width — the desktop rail no longer strips them. The tab keeps the accent band; a
   * group stands on its own tone, the one its rows' icons wear, in full ink. Folding changed
   * none of it (2026-12-23): the band is the same band, now the control that opens its group.
   */
  describe('heading bands', () => {
    it('sets every group subtitle on its own tone band, in full ink', () => {
      renderRail();
      const groups = buildSettingsShellModel(AVAILABLE).flatMap(tab => tab.groups);
      expect(groups.length).toBeGreaterThan(0);

      for (const group of groups) {
        for (const label of screen.getAllByText(`settings.groups.${group.key}`)) {
          expect(bandOf(label)).toHaveClass(
            SETTINGS_GROUP_TONES[group.key].band,
            'text-foreground'
          );
          expect(bandOf(label)).not.toHaveClass('lg:bg-transparent');
          expect(bandOf(label)).not.toHaveClass('text-muted-foreground');
          // The ink is the band's: the label adds no colour that would dodge the measure.
          expect(label.getAttribute('class') ?? '').not.toMatch(/\btext-(?!px-)|\bopacity-/);
        }
      }
    });

    it('keeps a gap under every group subtitle, so a current first row never merges into it', () => {
      // The tones are fixed and the current row follows the accent at a 10% tint too: under
      // every accent some group's band IS the current row's colour (sunset-dark on Security,
      // slate-dark on Personalization: OKLab distance under 0.004, measured at review), so only
      // a gap keeps the two shapes apart. Flush, the highlight lost its top edge into the band.
      renderRail({ activeToken: 'security-auth' });
      const groups = buildSettingsShellModel(AVAILABLE).flatMap(tab => tab.groups);
      for (const group of groups) {
        for (const label of screen.getAllByText(`settings.groups.${group.key}`)) {
          expect(bandOf(label)).toHaveClass('mb-1');
        }
      }
    });

    it('sets every tab title on the accent band', () => {
      renderRail();
      for (const tab of ['preferences', 'features']) {
        const title = screen.getByText(`settings.tabs.${tab}`);
        expect(title).toHaveClass('bg-primary/15', 'text-primary', 'rounded-lg');
        expect(title).not.toHaveClass('lg:bg-transparent');
      }
    });

    it('draws the chevron in the ink of its band, whatever icon style the person chose', () => {
      // The coloured icon families paint fixed hues, and nobody measured them against twelve
      // tones. The label over the band is the pair the contrast guard measures: a chevron in
      // the stroked family draws in `currentColor`, that same ink, and adds no colour to it.
      renderRail();
      expect(DEFAULT_ICON_STYLE).not.toBe('lucide');
      const groups = buildSettingsShellModel(AVAILABLE).flatMap(tab => tab.groups);
      for (const group of groups) {
        const chevron = chevronOf(group.key);
        expect(chevron).toHaveAttribute('aria-hidden', 'true');
        expect(chevron).toHaveAttribute('data-icon-style', 'lucide');
        expect(chevron?.getAttribute('class') ?? '').not.toMatch(/\btext-|\bopacity-/);
      }
      // The rule is the band's, not the rail's: a row's icon keeps the person's own style.
      expect(row(THEME).querySelector('svg')).toHaveAttribute(
        'data-icon-style',
        DEFAULT_ICON_STYLE
      );
    });
  });
});
