'use client';

import { createContext } from 'react';
import type { WritingSelection } from '@/types/writing';

export interface WordInsertionActions {
  image: (file: File, selection: WritingSelection) => void;
  table: (rows: number, columns: number) => void;
  retry: () => void;
  takeFocus: () => number | null;
  disabled: boolean;
  /** An insertion is on its way: its Retry says so and refuses another press. */
  busy: boolean;
  failed: boolean;
  retryable: boolean;
  message: string;
  cellLimit: number;
  byteLimit: number;
}
export const WordInsertionContext = createContext<WordInsertionActions | null>(null);
