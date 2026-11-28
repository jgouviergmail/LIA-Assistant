'use client';

import { NativeSelect } from '@/components/ui/native-select';
import { useSpaces } from '@/hooks/useSpaces';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';

export function WritingSpaces({
  lng,
  value,
  onChange,
}: {
  lng: Language;
  value: string;
  onChange: (value: string) => void;
}) {
  const { t } = useTranslation(lng);
  const { spaces, loading, error } = useSpaces();
  return (
    <div className="space-y-2">
      <NativeSelect
        label={t('writing.chooseSpace')}
        value={value}
        onChange={event => onChange(event.currentTarget.value)}
      >
        <option value="">{t('writing.noSpace')}</option>
        {spaces.map(space => (
          <option value={space.id} key={space.id}>
            {space.name}
          </option>
        ))}
      </NativeSelect>
      {loading && (
        <p role="status" className="text-sm text-muted-foreground">
          {t('writing.spacesLoading')}
        </p>
      )}
      {error && (
        <p role="alert" className="text-sm">
          {t('writing.loadError')}
        </p>
      )}
    </div>
  );
}
