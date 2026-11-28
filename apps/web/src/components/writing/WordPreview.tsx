'use client';

import { useContext, useLayoutEffect, useRef } from 'react';
import type { WordBlock } from '@/types/writing';
import { NativeWordLayout } from './NativeWordLayout';
import { listOffsets } from '@/lib/writing/word-paragraphs';
import { buildWordStructure, syncWordStructure } from '@/lib/writing/word-structure-dom';
import { paintWordContent } from '@/lib/writing/word-paint';

export function WordPreview({ blocks }: { blocks: readonly WordBlock[] }) {
  const layout = useContext(NativeWordLayout);
  const body = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    if (!body.current) return;
    const rows = buildWordStructure(body.current, blocks, layout?.structure);
    const offsets = listOffsets(blocks);
    for (const [index, block] of blocks.entries()) {
      paintWordContent(
        rows[index],
        block,
        offsets[index],
        layout?.paragraphs[block.id],
        layout?.pictureLabels
      );
    }
    syncWordStructure(body.current);
  }, [blocks, layout]);
  return (
    <div ref={body} className={layout ? 'min-w-0 bg-white p-3 text-black sm:p-5' : 'space-y-3'} />
  );
}
