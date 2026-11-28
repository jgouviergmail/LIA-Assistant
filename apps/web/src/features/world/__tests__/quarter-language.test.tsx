import { useState } from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import type { Language } from '@/i18n/settings';
import type { PracticeLanguage } from '@/types/training';
import fr from '../../../../locales/fr/translation.json';
import en from '../../../../locales/en/translation.json';
import { WorldQuarterLanguage } from '../WorldQuarterLanguage';

/** A key of a locale file, read as the interface reads it; the key itself when it is missing. */
function lookup(table: object, key: string): string {
  let node: unknown = table;
  for (const part of key.split('.'))
    node = typeof node === 'object' && node !== null ? Reflect.get(node, part) : undefined;
  return typeof node === 'string' ? node : key;
}
vi.mock('@/i18n/client', () => ({
  useTranslation: (lng: Language) => ({ t: (key: string) => lookup(lng === 'fr' ? fr : en, key) }),
}));

function Harness({ lng, chosen }: { lng: Language; chosen: PracticeLanguage[] }) {
  const [language, setLanguage] = useState<PracticeLanguage>('de');
  return (
    <WorldQuarterLanguage
      lng={lng}
      choice={{
        language,
        variant: language,
        languages: ['de', 'it', 'zh-CN'],
        choose: next => {
          chosen.push(next);
          setLanguage(next);
        },
      }}
    />
  );
}

it.each(['fr', 'en'] as const)(
  'lets the person choose which of their languages the quarter speaks, in %s',
  lng => {
    const chosen: PracticeLanguage[] = [];
    const words = lng === 'fr' ? fr : en;
    render(<Harness lng={lng} chosen={chosen} />);
    fireEvent.click(screen.getByRole('button', { name: words.world.quarter_language.title }));
    expect(screen.getByRole('dialog', { name: words.world.quarter_language.title })).toBeVisible();
    const german = screen.getByRole('button', { name: words.languageQuarter.names.de });
    expect(german).toHaveAttribute('aria-pressed', 'true');
    // The language it already speaks is no change to make.
    fireEvent.click(german);
    expect(chosen).toEqual([]);
    const chinese = screen.getByRole('button', { name: words.languageQuarter.names['zh-CN'] });
    fireEvent.click(chinese);
    expect(chosen).toEqual(['zh-CN']);
    expect(chinese).toHaveAttribute('aria-pressed', 'true');
    expect(german).toHaveAttribute('aria-pressed', 'false');
    expect(german).not.toBeDisabled();
  }
);
