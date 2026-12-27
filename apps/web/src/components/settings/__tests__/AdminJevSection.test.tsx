import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent } from '@testing-library/react';
import { renderWithProviders, screen, waitFor, within } from '@/__tests__/test-utils';
import apiClient from '@/lib/api-client';
import type { JevSettings, JevStatisticsResponse, JevUsage, JevUsageStatus } from '@/types/jev';
import AdminJevSection from '../AdminJevSection';

const endpoint = '/admin/llm-config/jev';
const localLabel = 'settings.admin.jev.usages.meeting_template';
const globalLabel = 'settings.admin.jev.globalLabel';
const foldTitle = 'settings.admin.jev.details.toggle';

function usage(name: JevUsage, over: Partial<JevUsageStatus> = {}): JevUsageStatus {
  return {
    usage: name,
    label_key: `settings.admin.jev.usages.${name}`,
    llm_type: `jev_${name}`,
    enabled: false,
    effective: false,
    readiness: 'ready',
    observes: false,
    gates: [],
    qualified: true,
    ...over,
  };
}

function settings(over: Partial<JevSettings> = {}): JevSettings {
  return {
    enabled: false,
    usages: [usage('meeting_template', { llm_type: 'meeting_template_selection', enabled: true })],
    ...over,
  };
}

const thresholdsEndpoint = '/admin/llm-config/jev/thresholds';
const statisticsEndpoint = '/admin/llm-config/jev/statistics?days=30';

function statistics(over: Partial<JevStatisticsResponse> = {}): JevStatisticsResponse {
  return {
    days: 30,
    since: '2026-10-10',
    calls: 0,
    cost_eur: 0,
    operations: 0,
    usages: [],
    ...over,
  };
}

/** The section reads its settings AND its statistics: each endpoint answers its own. */
function serveReads(current: JevSettings, stats: JevStatisticsResponse = statistics()) {
  return vi.spyOn(apiClient, 'get').mockImplementation(async requested => {
    if (requested === endpoint) return current;
    if (requested === statisticsEndpoint) return stats;
    throw new Error(`Unexpected request: ${requested}`);
  });
}
const thresholdsPrefix = 'settings.admin.jev.thresholds';
const sliderName = `${thresholdsPrefix}.sliderLabel`;
function emailUsage(value = 0.8): JevUsageStatus {
  return usage('email_classification', {
    enabled: true,
    effective: true,
    qualified: value === 0.8,
    gates: [
      {
        key: 'priority',
        kind: 'choice_concentration',
        scope: 'each',
        default: 0.8,
        minimum: 0.5,
        maximum: 1,
        value,
      },
    ],
  });
}

beforeEach(() => {
  vi.restoreAllMocks();
});

describe('Jev administration', () => {
  it.each(['memory_reference_presence', 'hitl_rejection', 'parameter_kind'] as const)(
    'shows %s off while preserving existing preferences and toggles it alone',
    async name => {
      const memoryLabel = `settings.admin.jev.usages.${name}`;
      const initial = settings({ enabled: true });
      initial.usages.push(usage(name));
      const saved = structuredClone(initial);
      saved.usages[1].enabled = true;
      saved.usages[1].effective = true;
      serveReads(initial);
      const save = vi.spyOn(apiClient, 'patch').mockResolvedValue(saved);
      const { user } = renderWithProviders(<AdminJevSection lng="en" />);
      const control = await screen.findByRole('switch', { name: memoryLabel });
      expect(control).not.toBeChecked();
      expect(screen.getByRole('switch', { name: localLabel })).toBeChecked();
      expect(screen.getByRole('switch', { name: globalLabel })).toBeChecked();
      await user.click(control);
      await waitFor(() => expect(control).toBeChecked());
      expect(save).toHaveBeenCalledWith(endpoint, { usage: name, enabled: true }, undefined);
      expect(screen.getByRole('switch', { name: localLabel })).toBeChecked();
    }
  );

  it('recovers from an initial failed read without guessing a switch state', async () => {
    let offline = true;
    const get = vi.spyOn(apiClient, 'get').mockImplementation(async requested => {
      if (requested === statisticsEndpoint) return statistics();
      if (offline) {
        offline = false;
        throw new Error('offline');
      }
      return settings();
    });
    const { user } = renderWithProviders(<AdminJevSection lng="en" />);
    expect(await screen.findByRole('alert')).toHaveTextContent('settings.admin.jev.loadError');
    expect(screen.queryByRole('switch')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'settings.admin.jev.refresh' }));
    expect(await screen.findByRole('switch', { name: localLabel })).toBeChecked();
    expect(get.mock.calls.filter(([requested]) => requested === endpoint)).toHaveLength(2);
  });
  it('does not claim OFF while the first read is pending', () => {
    vi.spyOn(apiClient, 'get').mockReturnValue(new Promise(() => {}));
    renderWithProviders(<AdminJevSection lng="en" />);
    expect(screen.queryByRole('switch')).not.toBeInTheDocument();
    expect(screen.getByRole('status', { name: 'common.loading' })).toBeInTheDocument();
  });

  it('lists the usages under their families, each family a named region', async () => {
    serveReads(
      settings({
        usages: [
          usage('story_repeat', { observes: true }),
          usage('meeting_template'),
          usage('execution_mode'),
          usage('memory_pin'),
          usage('consultation_path'),
        ],
      })
    );
    renderWithProviders(<AdminJevSection lng="en" />);
    const turn = await screen.findByRole('region', {
      name: /^settings\.admin\.jev\.families\.turn/,
    });
    // The server's order inside a family, the screen's order between families.
    expect(
      within(turn)
        .getAllByRole('switch')
        .map(control => control.getAttribute('id'))
    ).toEqual(['jev-execution_mode', 'jev-consultation_path']);
    const families = screen.getAllByRole('heading', { level: 3 });
    // The title is followed by the family's own count: read the name alone.
    const named = /families\.(turn|confirmation|labelling|memory|content|observation|other)/;
    expect(families.map(family => family.textContent?.match(named)?.[1])).toEqual([
      'turn',
      'memory',
      'content',
      'observation',
    ]);
    // A family holding no usage of this instance is not drawn.
    expect(
      screen.queryByRole('region', { name: /^settings\.admin\.jev\.families\.confirmation/ })
    ).not.toBeInTheDocument();
  });

  it('says what each usage is doing: running, waiting for the main switch, off, or unusable', async () => {
    serveReads(
      settings({
        enabled: true,
        usages: [
          usage('memory_pin', { enabled: true, effective: true }),
          usage('hitl_rejection'),
          usage('parameter_kind', { enabled: true, readiness: 'missing_key' }),
        ],
      })
    );
    renderWithProviders(<AdminJevSection lng="en" />);
    const row = (name: JevUsage) =>
      screen.findByRole('group', { name: `settings.admin.jev.usages.${name}` });
    expect(
      within(await row('memory_pin')).getByText('settings.admin.jev.state.active')
    ).toBeVisible();
    expect(
      within(await row('hitl_rejection')).getByText('settings.admin.jev.state.off')
    ).toBeVisible();
    const unusable = await row('parameter_kind');
    expect(within(unusable).getByText('settings.admin.jev.state.unready')).toBeVisible();
    // What is missing is said in the row, never behind its fold.
    expect(within(unusable).getByText('settings.admin.jev.readiness.missing_key')).toBeVisible();
  });

  it('keeps a local preference visible when the global circuit is off', async () => {
    serveReads(settings());
    renderWithProviders(<AdminJevSection lng="en" />);
    expect(await screen.findByRole('switch', { name: localLabel })).toBeChecked();
    expect(screen.getByRole('switch', { name: globalLabel })).not.toBeChecked();
    expect(screen.getByText('settings.admin.jev.state.standby')).toBeInTheDocument();
  });

  it('holds what a usage does, its thresholds and its statistics behind one fold', async () => {
    serveReads(
      settings({ usages: [emailUsage(), usage('story_repeat', { observes: true })] }),
      statistics({
        usages: [
          {
            usage: 'email_classification',
            calls: 0,
            cost_eur: 0,
            latency_p50_ms: null,
            outcomes: {},
            operations: 0,
            concluded: 0,
            tallies: {},
            gates: [],
          },
        ],
      })
    );
    const { user } = renderWithProviders(<AdminJevSection lng="en" />);
    const email = await screen.findByRole('group', {
      name: 'settings.admin.jev.usages.email_classification',
    });
    expect(within(email).getAllByText(foldTitle)).toHaveLength(1);
    expect(screen.queryByText('settings.admin.jev.usageHelp.email_classification')).toBeNull();
    await user.click(within(email).getByText(foldTitle));
    expect(
      within(email).getByText('settings.admin.jev.usageHelp.email_classification')
    ).toBeVisible();
    expect(
      within(email).getByRole('heading', { name: 'settings.admin.jev.details.thresholds' })
    ).toBeVisible();
    expect(
      within(email).getByRole('heading', { name: 'settings.admin.jev.details.statistics' })
    ).toBeVisible();
    // A usage listed with no gate draws no thresholds block.
    const observer = screen.getByRole('group', {
      name: 'settings.admin.jev.usages.story_repeat',
    });
    await user.click(within(observer).getByText(foldTitle));
    expect(
      within(observer).queryByRole('heading', { name: 'settings.admin.jev.details.thresholds' })
    ).not.toBeInTheDocument();
  });

  it('writes only the selected switch and renders the server response', async () => {
    serveReads(settings());
    const response = settings();
    response.usages[0].enabled = false;
    const save = vi.spyOn(apiClient, 'patch').mockResolvedValue(response);
    const { user } = renderWithProviders(<AdminJevSection lng="en" />);
    const control = await screen.findByRole('switch', { name: localLabel });
    await user.click(control);
    await waitFor(() => expect(control).not.toBeChecked());
    expect(save).toHaveBeenCalledWith(
      endpoint,
      { usage: 'meeting_template', enabled: false },
      undefined
    );
    expect(control).toHaveFocus();
    expect(screen.getByRole('status')).toHaveTextContent('settings.admin.jev.saved');
    expect(screen.getByText('settings.admin.jev.state.off')).toBeInTheDocument();
  });

  it('keeps the previous state and focus after a rejected save', async () => {
    serveReads(settings());
    vi.spyOn(apiClient, 'patch').mockRejectedValue(new Error('unavailable'));
    const { user } = renderWithProviders(<AdminJevSection lng="en" />);
    const control = await screen.findByRole('switch', { name: localLabel });
    await user.click(control);
    expect(await screen.findByRole('alert')).toHaveTextContent('settings.admin.jev.saveError');
    expect(control).toBeChecked();
    expect(control).toHaveFocus();
  });

  it('suppresses duplicate toggles while a save is pending', async () => {
    serveReads(settings());
    const save = vi.spyOn(apiClient, 'patch').mockReturnValue(new Promise(() => {}));
    const { user } = renderWithProviders(<AdminJevSection lng="en" />);
    const control = await screen.findByRole('switch', { name: globalLabel });
    await user.click(control);
    await user.click(control);
    expect(save).toHaveBeenCalledTimes(1);
    expect(control).toHaveAttribute('aria-disabled', 'true');
    expect(control).toHaveFocus();
  });

  it('publishes each gate with the bounds the server declares and a translated name', async () => {
    serveReads(settings({ usages: [emailUsage()] }));
    const { user } = renderWithProviders(<AdminJevSection lng="en" />);
    await user.click(await screen.findByText(foldTitle));
    const slider = await screen.findByRole('slider', { name: sliderName });
    expect(slider).toHaveAttribute('aria-valuemin', '0.5');
    expect(slider).toHaveAttribute('aria-valuemax', '1');
    expect(slider).toHaveAttribute('aria-valuenow', '0.8');
    expect(
      screen.getByText('settings.admin.jev.gates.email_classification.priority')
    ).toBeVisible();
    expect(
      screen.queryByText('settings.admin.jev.thresholds.outsideRecord')
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole('button', { name: 'settings.admin.jev.thresholds.reset' })
    ).not.toBeInTheDocument();
  });

  it('simulates a step of the keyboard and saves it, at the hundredth, only on Apply', async () => {
    serveReads(settings({ usages: [emailUsage()] }));
    const save = vi
      .spyOn(apiClient, 'patch')
      .mockResolvedValue(settings({ usages: [emailUsage(0.81)] }));
    const { user } = renderWithProviders(<AdminJevSection lng="en" />);
    await user.click(await screen.findByText(foldTitle));
    const slider = await screen.findByRole('slider', { name: sliderName });
    slider.focus();
    fireEvent.keyDown(slider, { key: 'ArrowRight' });

    // A simulation (owner request 2026-12-18): the value moves, nothing is written.
    expect(slider).toHaveAttribute('aria-valuenow', '0.81');
    expect(screen.getByText(`${thresholdsPrefix}.simulation`)).toBeVisible();
    expect(save).not.toHaveBeenCalled();

    await user.click(screen.getByRole('button', { name: `${thresholdsPrefix}.apply` }));
    await waitFor(() =>
      expect(save).toHaveBeenCalledWith(
        thresholdsEndpoint,
        { usage: 'email_classification', values: { priority: 0.81 } },
        undefined
      )
    );
    // Applied: the stored value is the one shown, the simulation is over, and the
    // keyboard is back on the slider the buttons acted on.
    await waitFor(() =>
      expect(screen.queryByText(`${thresholdsPrefix}.simulation`)).not.toBeInTheDocument()
    );
    expect(slider).toHaveAttribute('aria-valuenow', '0.81');
    expect(screen.getByRole('slider', { name: sliderName })).toHaveFocus();
    expect(await screen.findByText('settings.admin.jev.thresholds.outsideRecord')).toBeVisible();
  });

  it('shows the real value again, saving nothing, when the simulation is left', async () => {
    serveReads(settings({ usages: [emailUsage()] }));
    const save = vi.spyOn(apiClient, 'patch');
    const { user } = renderWithProviders(<AdminJevSection lng="en" />);
    await user.click(await screen.findByText(foldTitle));
    const slider = await screen.findByRole('slider', { name: sliderName });
    slider.focus();
    fireEvent.keyDown(slider, { key: 'ArrowRight' });
    fireEvent.keyDown(slider, { key: 'ArrowRight' });
    expect(slider).toHaveAttribute('aria-valuenow', '0.82');

    await user.click(screen.getByRole('button', { name: `${thresholdsPrefix}.backToReal` }));

    expect(slider).toHaveAttribute('aria-valuenow', '0.8');
    expect(screen.queryByText(`${thresholdsPrefix}.simulation`)).not.toBeInTheDocument();
    expect(slider).toHaveFocus();

    // Back on its notch by hand: the real value, the real figures, no simulation either.
    fireEvent.keyDown(slider, { key: 'ArrowRight' });
    fireEvent.keyDown(slider, { key: 'ArrowLeft' });
    expect(slider).toHaveAttribute('aria-valuenow', '0.8');
    expect(screen.queryByText(`${thresholdsPrefix}.simulation`)).not.toBeInTheDocument();
    expect(save).not.toHaveBeenCalled();
  });

  it('names a usage outside its qualified record without opening it, and puts its default back in one click', async () => {
    serveReads(settings({ usages: [emailUsage(0.6)] }));
    const save = vi
      .spyOn(apiClient, 'patch')
      .mockResolvedValue(settings({ usages: [emailUsage()] }));
    const { user } = renderWithProviders(<AdminJevSection lng="en" />);
    expect(await screen.findByText('settings.admin.jev.thresholds.outsideRecord')).toBeVisible();
    await user.click(screen.getByText(foldTitle));
    await user.click(screen.getByRole('button', { name: 'settings.admin.jev.thresholds.reset' }));
    await waitFor(() =>
      expect(save).toHaveBeenCalledWith(
        thresholdsEndpoint,
        { usage: 'email_classification', values: { priority: 0.8 } },
        undefined
      )
    );
    await waitFor(() =>
      expect(
        screen.queryByText('settings.admin.jev.thresholds.outsideRecord')
      ).not.toBeInTheDocument()
    );
    // The button left with the default it restored; the focus did not fall to the page.
    expect(
      screen.queryByRole('button', { name: 'settings.admin.jev.thresholds.reset' })
    ).not.toBeInTheDocument();
    expect(screen.getByRole('slider', { name: sliderName })).toHaveFocus();
    expect(screen.getByRole('slider', { name: sliderName })).toHaveAttribute(
      'aria-valuenow',
      '0.8'
    );
  });

  it('names each gate as a group, so two resets of one usage stay distinct', async () => {
    const email = emailUsage(0.6);
    email.gates.push({ ...email.gates[0], key: 'category', value: 0.7 });
    serveReads(settings({ usages: [email] }));
    const save = vi.spyOn(apiClient, 'patch').mockReturnValue(new Promise(() => {}));
    const { user } = renderWithProviders(<AdminJevSection lng="en" />);
    await user.click(await screen.findByText(foldTitle));
    const category = screen.getByRole('group', {
      name: 'settings.admin.jev.gates.email_classification.category',
    });
    expect(within(category).getByRole('slider', { name: sliderName })).toHaveAttribute(
      'aria-valuenow',
      '0.7'
    );
    await user.click(
      within(category).getByRole('button', { name: 'settings.admin.jev.thresholds.reset' })
    );
    expect(save).toHaveBeenCalledWith(
      thresholdsEndpoint,
      { usage: 'email_classification', values: { category: 0.8 } },
      undefined
    );
  });

  it('says a failed save and keeps the simulation, to apply it again', async () => {
    serveReads(settings({ usages: [emailUsage()] }));
    vi.spyOn(apiClient, 'patch').mockRejectedValue(new Error('unavailable'));
    const { user } = renderWithProviders(<AdminJevSection lng="en" />);
    await user.click(await screen.findByText(foldTitle));
    const slider = await screen.findByRole('slider', { name: sliderName });
    slider.focus();
    fireEvent.keyDown(slider, { key: 'ArrowRight' });
    await user.click(screen.getByRole('button', { name: `${thresholdsPrefix}.apply` }));
    expect(await screen.findByRole('alert')).toHaveTextContent('settings.admin.jev.saveError');
    // The stored value did not move, and the choice is not lost: still a simulation.
    expect(slider).toHaveAttribute('aria-valuenow', '0.81');
    expect(screen.getByText(`${thresholdsPrefix}.simulation`)).toBeVisible();
    expect(screen.getByRole('button', { name: `${thresholdsPrefix}.apply` })).toBeVisible();
  });

  it('allows switching OFF even when configuration became unavailable', async () => {
    const initial = settings({ enabled: true });
    initial.usages[0].readiness = 'missing_key';
    serveReads(initial);
    const save = vi.spyOn(apiClient, 'patch').mockResolvedValue(settings());
    const { user } = renderWithProviders(<AdminJevSection lng="en" />);
    await user.click(await screen.findByRole('switch', { name: globalLabel }));
    await waitFor(() =>
      expect(save).toHaveBeenCalledWith(endpoint, { usage: null, enabled: false }, undefined)
    );
  });
});
