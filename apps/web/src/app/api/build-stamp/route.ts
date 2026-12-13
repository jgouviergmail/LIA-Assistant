import { NextResponse } from 'next/server';
import { THIS_BUILD, type ServedBuild } from '@/lib/build-stamp';

export const dynamic = 'force-dynamic';

/**
 * The build this server serves, so that a page opened before a deployment can
 * tell it runs another one (`lib/page-freshness.ts`). Asked at request time and
 * never kept: a cached answer would describe the server that was replaced.
 */
export function GET(): NextResponse<ServedBuild> {
  return NextResponse.json({ build: THIS_BUILD }, { headers: { 'Cache-Control': 'no-store' } });
}
