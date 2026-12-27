'use client';

/**
 * Counts one view of the demo page, credential-less (`demo_viewed`, the event the guided
 * showroom used to send): the funnel keeps its rung between the home page and the click on
 * « Ouvrir la démo ». Once per mount, Strict Mode's second effect included.
 */

import { useEffect, useRef } from 'react';

import { trackShowroomEvent } from '@/lib/product-telemetry';

export function DemoAccessViewed() {
  const counted = useRef(false);

  useEffect(() => {
    if (counted.current) return;
    counted.current = true;
    trackShowroomEvent('demo_viewed');
  }, []);

  return null;
}
