import { NextResponse } from 'next/server';
import { resolveAvatarStyleRollout, runtimeUiConfig, type RuntimeUiConfig } from '@/lib/runtime-ui';

export const dynamic = 'force-dynamic';

/** Read only the non-secret operator options, at request time (ADR-342). */
export function GET(): NextResponse<RuntimeUiConfig> {
  return NextResponse.json(
    runtimeUiConfig(
      resolveAvatarStyleRollout(
        process.env.AVATAR_STYLE_ROLLOUT_ID,
        process.env.AVATAR_STYLE_ROLLOUT_STYLE
      )
    ),
    { headers: { 'Cache-Control': 'no-store' } }
  );
}
