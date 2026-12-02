import { describe, expect, it } from 'vitest';
import { PEOPLE, PERSON_IDS, POSES } from '../art/people';
import { DESK, type Pixels } from '../art/pixels';
import { drawRoom, drawScene, type SceneState } from './draw';
import { EXAMPLES } from './examples';
import { buttonFor, cartAt, fitTo, LAYOUTS, type Layout, type PlaceId } from './layout';
import { PLACE_IDS, placeName } from './OfficeScene';

/** What is drawn, as text. */
function drawn(draw: (ctx: Pixels) => void): string {
  const rects: string[] = [];
  draw({
    fillStyle: '',
    fillRect(...box) {
      rects.push(`${box} ${this.fillStyle}`);
    },
  });
  return rects.join('\n');
}

/** The colour of every pixel, row by row. */
function painted(layout: Layout, state: SceneState): string[] {
  const pixels = new Array<string>(layout.w * layout.h).fill('');
  const ctx: Pixels = {
    fillStyle: '',
    fillRect(x, y, w, h) {
      for (let row = Math.max(0, y); row < Math.min(layout.h, y + h); row += 1) {
        pixels.fill(
          String(this.fillStyle),
          row * layout.w + Math.max(0, x),
          row * layout.w + Math.min(layout.w, x + w)
        );
      }
    },
  };
  drawScene(ctx, layout, state, 0);
  return pixels;
}

describe('fitTo', () => {
  const DENSITIES = [1, 1.25, 1.5, 2, 2.625, 3];

  it.each(DENSITIES)('is sharp, fits and is large enough to use, at %sx', (density) => {
    for (let space = 288; space <= 2000; space += 1) {
      const { layout, width } = fitTo(space, density);
      const pixels = (width * density) / layout.w;
      expect(pixels).toBeCloseTo(Math.round(pixels), 6);
      expect(width).toBeLessThanOrEqual(space);
      expect(width / layout.w).toBeGreaterThanOrEqual(layout.name === 'wide' ? 1.5 : 1);
      // Never much smaller than there is room for.
      if (layout.name === 'phone') expect(width).toBeGreaterThanOrEqual(Math.min(space, 528) / 2);
    }
  });

  it('is wide only when that is easy to read', () => {
    const name = (space: number, density: number) => fitTo(space, density).layout.name;
    expect([name(639, 3), name(640, 2), name(640, 1), name(767, 1), name(768, 1)]).toEqual([
      'phone', 'wide', 'phone', 'phone', 'wide',
    ]);
    expect(fitTo(767, 1).width).toBe(528);
    expect(fitTo(3000, 1).width).toBe(1536);
  });
});

describe('names', () => {
  const { poses } = EXAMPLES.Quiet;

  it('begin with the label, then say who it is and what they are doing', () => {
    expect(placeName('value', poses)).toBe('Value: Valuation analyst. Idle');
    expect(placeName('value', { ...poses, value: 'problem' })).toBe(
      'Value: Valuation analyst. Has a problem'
    );
    expect(placeName('mine', poses)).toBe('Your desk');
  });

  it('are all different, and change with each state', () => {
    expect(new Set(PLACE_IDS.map((id) => placeName(id, poses))).size).toBe(PLACE_IDS.length);
    PERSON_IDS.forEach((id) => {
      const names = POSES.map((pose) => placeName(id, { ...poses, [id]: pose }));
      names.forEach((name) => expect(name).toContain(PEOPLE[id]));
      expect(new Set(names).size).toBe(POSES.length);
    });
  });
});

describe.each(Object.values(LAYOUTS))('the $name office', (layout) => {
  it('has a place for everything, and nothing else', () => {
    const ids = [...Object.keys(layout.desks), ...Object.keys(layout.places)];
    expect(ids.sort()).toEqual([...PLACE_IDS].sort());
  });

  it('has every button inside the picture, and none on top of another', () => {
    const boxes = PLACE_IDS.map((id: PlaceId) => ({ id, ...buttonFor(layout, id) }));
    boxes.forEach((a, i) => {
      expect(Math.min(a.x, a.y)).toBeGreaterThanOrEqual(0);
      expect(a.x + a.w).toBeLessThanOrEqual(layout.w);
      expect(a.y + a.h).toBeLessThanOrEqual(layout.h);
      boxes.slice(i + 1).forEach((b) => {
        const apart = a.x + a.w <= b.x || b.x + b.w <= a.x || a.y + a.h <= b.y || b.y + b.h <= a.y;
        expect(apart, `${a.id} and ${b.id}`).toBe(true);
      });
    });
  });

  it('moves the folder from stop to stop, without leaving the picture or jumping', () => {
    PERSON_IDS.slice(1).forEach((to, i) => {
      const from = PERSON_IDS[i];
      expect(cartAt(layout, from, to, 0)).toEqual(layout.stops[from]);
      expect(cartAt(layout, from, to, 1)).toEqual(layout.stops[to]);
      let last = layout.stops[from];
      for (let part = 0; part <= 1; part += 0.01) {
        const at = cartAt(layout, from, to, part);
        expect(at.x > 0 && at.x < layout.w && at.y > 0 && at.y < layout.h).toBe(true);
        expect(Math.abs(at.x - last.x) + Math.abs(at.y - last.y)).toBeLessThan(8);
        last = at;
      }
    });
    expect(cartAt(layout, 'value', 'value', 0.5)).toEqual(layout.stops.value);
  });

  it('never hides the bubble of someone in front of the folder', () => {
    const poses = Object.fromEntries(
      PERSON_IDS.map((id) => [id, 'working'])
    ) as SceneState['poses'];
    const without = painted(layout, { poses, cart: null });
    let passed = 0;
    PERSON_IDS.slice(1).forEach((to, i) => {
      for (let step = 0; step <= 10; step += 1) {
        const cart = { from: PERSON_IDS[i], to, part: step / 10 };
        const at = cartAt(layout, cart.from, cart.to, cart.part);
        const pixels = painted(layout, { poses, cart });
        PERSON_IDS.forEach((id) => {
          const desk = layout.desks[id];
          if (desk.y + DESK.h <= at.y) return; // the folder is in front of this one
          const [x, y] = [desk.x + 14, desk.y - 35]; // inside the bubble's corners
          for (let row = y; row < y + 11; row += 1) {
            const line = row * layout.w;
            expect(pixels.slice(line + x, line + x + 15)).toEqual(
              without.slice(line + x, line + x + 15)
            );
          }
          // The cart and its folder are 21 pixels wide and 20 high.
          if (Math.abs(at.x - (x + 7)) < 17 && at.y >= y && at.y - 20 < y + 11) passed += 1;
        });
      }
    });
    // The cart does go behind some, or this would check nothing.
    expect(passed).toBeGreaterThan(0);
  });

  it('draws only what it is given, and the same every time', () => {
    const quiet: SceneState = { poses: EXAMPLES.Quiet.poses, cart: null };
    const scene = (state: SceneState) => drawn((ctx) => drawScene(ctx, layout, state, 0));
    expect(scene(quiet)).toBe(scene(quiet));
    expect(drawn((ctx) => drawRoom(ctx, layout))).toBe(drawn((ctx) => drawRoom(ctx, layout)));

    const all = [scene(quiet), scene({ ...quiet, cart: { from: 'front', to: 'front', part: 1 } })];
    PERSON_IDS.forEach((id) =>
      POSES.slice(1).forEach((pose) =>
        all.push(scene({ ...quiet, poses: { ...quiet.poses, [id]: pose } }))
      )
    );
    expect(new Set(all).size).toBe(all.length);
  });
});
