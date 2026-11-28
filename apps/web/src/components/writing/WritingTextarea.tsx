'use client';

import { useLayoutEffect, useRef, type RefObject } from 'react';
import { Textarea, type TextareaProps } from '@/components/ui/textarea';
import { cn } from '@/lib/utils';

/** Fit wrapped text after a value or width change, including inside a reopened disclosure. */
export function useWritingTextareaFit(
  ref: RefObject<HTMLTextAreaElement | null>,
  value: string,
  enabled = true
) {
  useLayoutEffect(() => {
    const field = ref.current;
    if (!enabled || !field) return;
    let observedWidth = 0;
    const fit = () => {
      observedWidth = field.offsetWidth;
      if (!observedWidth) return;
      const scroll = field.scrollTop;
      field.style.height = 'auto';
      const border = field.offsetHeight - field.clientHeight;
      field.style.height = `${field.scrollHeight + border}px`;
      field.scrollTop = scroll;
    };
    fit();
    const observer = new ResizeObserver(() => {
      if (field.offsetWidth !== observedWidth) fit();
    });
    observer.observe(field);
    return () => observer.disconnect();
  }, [enabled, ref, value]);
}

export function WritingTextarea({
  label,
  value,
  className,
  ...props
}: Omit<TextareaProps, 'label' | 'value'> & { label: string; value: string }) {
  const field = useRef<HTMLTextAreaElement>(null);
  useWritingTextareaFit(field, value);
  return (
    <Textarea
      {...props}
      ref={field}
      label={label}
      value={value}
      className={cn('min-h-36 max-h-[56svh] resize-none leading-relaxed', className)}
    />
  );
}
