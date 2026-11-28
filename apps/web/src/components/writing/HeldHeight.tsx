'use client';

import { useEffect, useRef, useState, type ReactNode } from 'react';

/**
 * A block that stays as tall as it last stood while what it shows is being replaced
 * (`holding`). A page that suddenly gets shorter than the place the person scrolled to is sent
 * back to its top by the browser: holding the height keeps the window where it is until the
 * new content is laid out.
 */
export function HeldHeight({
  holding,
  hidden,
  className,
  children,
}: {
  holding: boolean;
  hidden?: boolean;
  className?: string;
  children: ReactNode;
}) {
  const block = useRef<HTMLDivElement>(null);
  const [height, setHeight] = useState(0);

  useEffect(() => {
    const element = block.current;
    // While it holds, the block measures its own reserve: what it last showed still stands.
    if (!element || holding || typeof ResizeObserver !== 'function') return;
    const observer = new ResizeObserver(() => {
      // A hidden block measures nothing, and says nothing of what it will show again.
      if (element.offsetHeight > 0) setHeight(element.offsetHeight);
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, [holding]);

  return (
    <div
      ref={block}
      hidden={hidden}
      className={className}
      style={holding && height > 0 ? { minHeight: height } : undefined}
    >
      {children}
    </div>
  );
}
