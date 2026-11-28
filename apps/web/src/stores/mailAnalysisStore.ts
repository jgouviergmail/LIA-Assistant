import { create } from 'zustand';

/**
 * The person's channel event saying what their inbox analysis panel shows changed: a read
 * added or took rows, a mail was analysed, failed or found gone (ADR-320). Its name is the
 * API's (`infrastructure/scheduler/mail_analysis_runs.MAIL_ANALYSIS_SIGNAL`).
 */
export const MAIL_ANALYSIS_SIGNAL = 'mail_analysis';

interface MailAnalysisSignalState {
  /** How many times the server said the panel changed: the owning hook compares it. */
  refreshRequests: number;
  /** The panel changed, or the channel was down and may have missed it: read it again. */
  requestRefresh: () => void;
  /**
   * How many open panels listen for the signal. While one does, the person's channel stays
   * open off the chat even with the companion minimized (`CompanionPresence`): a panel that
   * hears nothing stays on « reading » until the page is reloaded.
   */
  listeners: number;
  /** An open panel listens; the function returned stops it listening. */
  listen: () => () => void;
}

/** Ephemeral, never persisted: a counter only ever grows, the hook never clears it. */
export const useMailAnalysisSignalStore = create<MailAnalysisSignalState>(set => ({
  refreshRequests: 0,
  requestRefresh: () => set(state => ({ refreshRequests: state.refreshRequests + 1 })),
  listeners: 0,
  listen: () => {
    set(state => ({ listeners: state.listeners + 1 }));
    let listening = true;
    return () => {
      // Stopping twice stops once: a cleanup that runs again never takes another's place.
      if (!listening) return;
      listening = false;
      set(state => ({ listeners: Math.max(0, state.listeners - 1) }));
    };
  },
}));
