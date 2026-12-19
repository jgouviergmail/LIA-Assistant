'use client';

import { SpacesManager } from '@/components/spaces/SpacesManager';

/**
 * The knowledge spaces page. The screen itself lives in `SpacesManager`,
 * which the library of the world mounts too — one implementation for both
 * doors. The settings no longer carry it (owner request 2026-12-18).
 */
export default function SpacesPage() {
  return <SpacesManager />;
}
