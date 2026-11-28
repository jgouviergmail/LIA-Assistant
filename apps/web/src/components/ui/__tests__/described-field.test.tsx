import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { DescribedField } from '../described-field';
import { Input } from '../input';
import { Type } from '@/lib/icons';

describe('DescribedField', () => {
  it.each([
    ['Exercise title', 'Choose a title you will recognize in history.'],
    ['Titre de l’exercice', 'Choisissez un titre facile à retrouver.'],
  ])('attaches the preceding explanation to %s', (label, description) => {
    render(
      <DescribedField label={label} description={description}>
        {hint => <Input id={`${hint}-control`} aria-describedby={hint} />}
      </DescribedField>
    );
    const control = screen.getByRole('textbox', { name: label });
    expect(control).toHaveAccessibleDescription(description);
    expect(
      screen.getByText(description).compareDocumentPosition(control) &
        Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy();
  });

  it.each([
    ['Exercise title', 'Choose a title you will recognize in history.'],
    ['Titre de l’exercice', 'Choisis un titre facile à retrouver.'],
  ])('puts a decorative theme icon before %s without renaming the field', (label, description) => {
    const { container } = render(
      <DescribedField icon={Type} label={label} description={description}>
        {hint => <Input id={`${hint}-control`} aria-describedby={hint} />}
      </DescribedField>
    );
    // The name is the label alone: the icon is decorative.
    expect(screen.getByRole('textbox', { name: label })).toHaveAccessibleDescription(description);
    const icon = container.querySelector('label svg')!;
    expect(icon).toHaveAttribute('aria-hidden', 'true');
    // A title icon is never grey (apps/web/CLAUDE.md).
    expect(icon.getAttribute('class')).toContain('text-primary');
    // Before the words: the label's first child is the icon.
    expect(container.querySelector('label')!.firstElementChild?.contains(icon)).toBe(true);
  });
});
