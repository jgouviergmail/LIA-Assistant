import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';

import { TrainingWords, useTrainingWord, type TheatreWord } from '../TrainingWords';

afterEach(cleanup);

function Probe({ word }: { word: TheatreWord }) {
  const say = useTrainingWord();
  return <p>{say(word)}</p>;
}

describe('the words a feature hosting the Theatre components uses', () => {
  it('are the Theatre own without a host to word them', () => {
    render(<Probe word="theatre.costs.title" />);

    expect(screen.getByText('theatre.costs.title')).toBeInTheDocument();
  });

  it('are the host own where it words a key, and the Theatre own elsewhere', () => {
    render(
      <TrainingWords words={{ 'theatre.costs.title': 'languageQuarter.words.usage' }}>
        <Probe word="theatre.costs.title" />
        <Probe word="theatre.history_hint" />
      </TrainingWords>
    );

    expect(screen.getByText('languageQuarter.words.usage')).toBeInTheDocument();
    expect(screen.getByText('theatre.history_hint')).toBeInTheDocument();
  });
});
