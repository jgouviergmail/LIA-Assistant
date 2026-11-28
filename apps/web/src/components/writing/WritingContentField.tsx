'use client';

import { useRef, type RefObject } from 'react';
import { Textarea, type TextareaProps } from '@/components/ui/textarea';
import { cn } from '@/lib/utils';
import { useWritingTextareaFit } from './WritingTextarea';

const EDITOR_SPACING = 'px-3 py-2 text-base leading-relaxed md:text-sm';

interface Props extends TextareaProps {
  id: string;
  value: string;
  editor?: RefObject<HTMLTextAreaElement | null>;
  typography?: string;
  fit?: boolean;
}

export function WritingContentField({
  value,
  editor,
  id,
  typography,
  fit = false,
  className,
  ...props
}: Props) {
  const local = useRef<HTMLTextAreaElement>(null);
  const field = editor ?? local;
  useWritingTextareaFit(field, value, fit);
  return (
    <div className="min-w-0 space-y-3">
      <div className="relative isolate rounded-lg bg-[color:var(--lia-field-background,var(--color-background))]">
        <Textarea
          {...props}
          ref={field}
          id={id}
          value={value}
          dir="auto"
          className={cn(
            'relative',
            fit && 'max-h-[56svh] resize-none',
            EDITOR_SPACING,
            typography,
            className
          )}
        />
      </div>
    </div>
  );
}
