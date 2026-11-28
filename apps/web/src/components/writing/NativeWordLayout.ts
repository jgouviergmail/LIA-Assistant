'use client';

import { createContext } from 'react';
import type { NativeWordPresentation } from '@/types/writing';

/** Shared by the live editor and preview. Source appearance never enters a save command. */
export const NativeWordLayout = createContext<NativeWordPresentation | undefined>(undefined);
