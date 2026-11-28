import { describe, expect, it } from 'vitest';
import { WORLD } from '../definition';
import { FolkView } from '../folk-view';
import { venueOfProp } from '../language-quarter';
import { FOLK_ATTEND_RADIUS, type Folk } from '../quarter-folk';
import { createSimulation } from '../simulation';

function member(id: string): Folk {
  const found = createSimulation(WORLD, 1).folk.find(person => person.id === id);
  if (!found) throw new Error('nobody called ' + id);
  return found;
}

describe("what a click on one of the quarter's people opens", () => {
  it('a resident: a conversation with them', () => {
    expect(new FolkView(WORLD).target(member('resident.painter'))).toEqual({
      kind: 'folk',
      id: 'resident.painter',
    });
  });

  it('a keeper: its venue, by the house it stands for', () => {
    const cafe = WORLD.props.find(prop => venueOfProp(prop) === 'cafe');
    if (!cafe) throw new Error('the quarter has a café');
    expect(new FolkView(WORLD).target(member('keeper.cafe'))).toEqual({
      kind: 'object',
      id: cafe.id,
    });
  });

  it('nothing, for a keeper whose house the World does not hold', () => {
    const bare = { ...WORLD, props: WORLD.props.filter(prop => venueOfProp(prop) !== 'cafe') };
    expect(new FolkView(bare).target(member('keeper.cafe'))).toBeNull();
  });
});

describe('the name a character shows', () => {
  it('only near the person, and only once the quarter has words', () => {
    const view = new FolkView(WORLD);
    const painter = member('resident.painter');
    const { x, y } = painter.position;
    const near = { x: x + FOLK_ATTEND_RADIUS - 0.1, y };
    const far = { x: x + FOLK_ATTEND_RADIUS + 0.1, y };
    expect(view.label(painter, near)).toBeNull();

    view.setPeople({ 'resident.painter': { name: 'Marco', greeting: 'Salve!' } });
    expect(view.label(painter, near)).toBe('Marco');
    expect(view.label(painter, far)).toBeNull();
  });
});
