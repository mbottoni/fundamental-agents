import { describe, expect, it } from 'vitest';
import { ALL_ART, PERSON_WIDTH, type PersonId } from './characters';
import { buttonFor, cartAt, LAYOUTS, type PlaceId } from './layout';
import { MOODS, PALETTES } from './palette';
import {
  canSkip, CASES, folder, hasReport, isReplay, next, poses, sentence, STEPS, stepState,
  type Case, type Story,
} from './story';

/** Every moment of one case, from the request to the end. */
function moments(which: Case): Story[] {
  const all: Story[] = [{ at: 'asking', which }];
  for (let coming = next(all[0]); coming; coming = next(coming.story)) {
    expect(coming.after).toBeGreaterThan(0);
    all.push(coming.story);
    expect(all.length).toBeLessThan(50);
  }
  return all;
}

const PEOPLE: PersonId[] = ['front', ...STEPS.map((step) => step.id)];

describe('what the characters show', () => {
  it('has nobody working before anything is asked for', () => {
    expect(Object.values(poses({ at: 'ready' }))).toEqual(PEOPLE.map(() => 'idle'));
    expect(folder({ at: 'ready' })).toBeNull();
  });

  it.each(CASES)('has a person work only while their own step does (%s)', (which) => {
    for (const story of moments(which)) {
      const working = PEOPLE.filter((id) => poses(story)[id] === 'working');
      const expected =
        story.at === 'working' ? [STEPS[story.step].id] : story.at === 'asking' ? ['front'] : [];
      expect(working).toEqual(expected);
      // The text and the picture always say the same.
      STEPS.forEach((step, i) => {
        const state = stepState(story, i);
        const shown = poses(story)[step.id];
        expect(shown).toBe(['working', 'done', 'problem'].includes(state) ? state : 'idle');
      });
      expect(sentence(story)).not.toBe('');
    }
  });

  it('does each step once, in order, for a new report', () => {
    const done = moments('normal').filter((story) => story.at === 'working');
    expect(done.map((story) => story.at === 'working' && story.step)).toEqual([0, 1, 2, 3, 4]);
    expect(moments('normal').at(-1)).toEqual({ at: 'finished' });
  });

  it('has nobody do any work for a report that is already on file', () => {
    const all = moments('onFile');
    expect(all.some((story) => story.at === 'working' || story.at === 'moving')).toBe(false);
    const last = all[all.length - 1];
    expect(STEPS.map((_, i) => stepState(last, i))).toEqual(STEPS.map(() => 'notNeeded'));
    expect(STEPS.map((step) => poses(last)[step.id])).toEqual(STEPS.map(() => 'idle'));
    expect(sentence(last)).toContain('already have this report');
  });

  it('stops at the step that failed, with no report and nobody after it', () => {
    const last = moments('failure').at(-1)!;
    expect(STEPS.map((_, i) => stepState(last, i))).toEqual([
      'problem', 'notStarted', 'notStarted', 'notStarted', 'notStarted',
    ]);
    expect(hasReport(last)).toBe(false);
  });

  it('opens a report only once there is one', () => {
    for (const which of CASES) {
      const all = moments(which);
      all.slice(0, -1).forEach((story) => expect(hasReport(story)).toBe(false));
    }
  });

  it('never calls the wait for the SEC a replay, and never skips it', () => {
    for (const story of CASES.flatMap(moments)) {
      const step = story.at === 'moving' || story.at === 'working' ? story.step : null;
      expect(isReplay(story)).toBe(step !== null && step > 0);
      if (canSkip(story)) expect(isReplay(story)).toBe(true);
    }
    expect(moments('normal').some(canSkip)).toBe(true);
  });
});

describe('the art', () => {
  it.each(Object.entries(ALL_ART))('has rows of one width in %s', (_name, rows) => {
    rows.forEach((row) => expect(row).toMatch(new RegExp(`^[.KSsHhEMGWCcAa]{${PERSON_WIDTH}}$`)));
  });

  it('gives each person a shape of their own, without colour', () => {
    const shapes = PEOPLE.map((id) => ALL_ART[id].map((row) => row.replace(/[^.]/g, '#')).join('\n'));
    expect(new Set(shapes).size).toBe(PEOPLE.length);
  });

  it('has every colour in every mood', () => {
    const names = Object.keys(PALETTES.cosy).sort();
    MOODS.forEach((mood) => expect(Object.keys(PALETTES[mood]).sort()).toEqual(names));
  });
});

describe.each(Object.values(LAYOUTS))('the $name office', (layout) => {
  const ids = [...Object.keys(layout.desks), ...Object.keys(layout.places)] as PlaceId[];

  it('has every button inside the picture, and none on top of another', () => {
    const boxes = ids.map((id) => ({ id, ...buttonFor(layout, id) }));
    boxes.forEach((a, i) => {
      expect(a.x).toBeGreaterThanOrEqual(0);
      expect(a.y).toBeGreaterThanOrEqual(0);
      expect(a.x + a.w).toBeLessThanOrEqual(layout.w);
      expect(a.y + a.h).toBeLessThanOrEqual(layout.h);
      boxes.slice(i + 1).forEach((b) => {
        const apart = a.x + a.w <= b.x || b.x + b.w <= a.x || a.y + a.h <= b.y || b.y + b.h <= a.y;
        expect(apart, `${a.id} and ${b.id}`).toBe(true);
      });
    });
  });

  it('moves the folder from one stop to the next, without leaving the picture or jumping', () => {
    const order = PEOPLE;
    order.slice(1).forEach((to, i) => {
      const from = order[i];
      expect(cartAt(layout, from, to, 0)).toEqual(layout.stops[from]);
      expect(cartAt(layout, from, to, 1)).toEqual(layout.stops[to]);
      let last = layout.stops[from];
      for (let part = 0; part <= 1; part += 0.01) {
        const at = cartAt(layout, from, to, part);
        expect(at.x).toBeGreaterThan(0);
        expect(at.x).toBeLessThan(layout.w);
        expect(Math.abs(at.x - last.x) + Math.abs(at.y - last.y)).toBeLessThan(8);
        last = at;
      }
    });
    expect(cartAt(layout, 'value', 'value', 0.5)).toEqual(layout.stops.value);
  });
});
