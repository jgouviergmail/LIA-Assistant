import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { TheatreExchangeLanguage } from '../TheatreExchangeLanguage';

vi.mock('@/i18n/client', () => ({ useTranslation: () => ({ t: (key: string) => key }) }));
afterEach(cleanup);

describe('the language of the exchange', () => {
  it('offers the application language first, then the six languages under their own names', () => {
    render(<TheatreExchangeLanguage value={null} disabled={false} lng="fr" onChange={vi.fn()} />);

    const select = screen.getByRole('combobox', { name: 'theatre.exchange_language' });
    expect(select).toHaveValue('');
    expect(select).toHaveAccessibleDescription('theatre.help.exchange_language');
    expect(screen.getAllByRole('option').map(option => option.textContent)).toEqual([
      'theatre.exchange_language_own',
      'Français',
      'English',
      'Español',
      'Deutsch',
      'Italiano',
      '简体中文',
    ]);
  });

  it('hands over the code the API names, and nothing for the application language', () => {
    const onChange = vi.fn();
    render(<TheatreExchangeLanguage value="en" disabled={false} lng="fr" onChange={onChange} />);
    const select = screen.getByRole('combobox', { name: 'theatre.exchange_language' });
    expect(select).toHaveValue('en');

    fireEvent.change(select, { target: { value: 'zh-CN' } });
    fireEvent.change(select, { target: { value: '' } });

    expect(onChange.mock.calls).toEqual([['zh-CN'], [null]]);
  });

  it('is locked for a retried passage, whose dialogue was held in it', () => {
    render(<TheatreExchangeLanguage value="en" disabled lng="fr" onChange={vi.fn()} />);

    expect(screen.getByRole('combobox', { name: 'theatre.exchange_language' })).toBeDisabled();
  });
});
