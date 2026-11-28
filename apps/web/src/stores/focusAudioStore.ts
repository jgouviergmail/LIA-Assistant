import { create } from 'zustand';

/** Ephemeral audio ownership only; no Focus content, account id or browser persistence. */
export const useFocusAudioStore = create<{
  owner: symbol | null;
  claim: (owner: symbol) => void;
  release: (owner: symbol) => void;
}>(set => ({
  owner: null,
  claim: owner => set({ owner }),
  release: owner => set(state => (state.owner === owner ? { owner: null } : state)),
}));
