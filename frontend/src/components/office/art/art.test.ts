import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join, relative } from 'node:path';
import { describe, expect, it } from 'vitest';
import { ALL_ART, COLOURS, FIXED, PERSON_WIDTH, POSES, type PersonId } from './characters';
import credits from './CREDITS.json';
import * as furniture from './furniture';
import { PALETTE } from './palette';
import { PEOPLE, PIECES, type Piece } from './pieces';
import { LETTERS } from './PixelText';
import type { Pixels } from './pixels';

const HERE = 'src/components/office/art';
const IDS = Object.keys(PEOPLE) as PersonId[];
const FRAMES = Array.from({ length: 120 }, (_, frame) => frame);

type Rect = [x: number, y: number, w: number, h: number, colour: string];

/** What one state draws, without a real canvas. */
function drawn(state: Piece['states'][number], frame: number): Rect[] {
  const rects: Rect[] = [];
  const ctx: Pixels = {
    fillStyle: '',
    fillRect(x, y, w, h) {
      rects.push([x, y, w, h, String(this.fillStyle)]);
    },
  };
  state.draw(ctx, frame);
  return rects;
}

const everyState = PIECES.flatMap((piece) =>
  piece.states.map((state) => ({ piece, state, title: `${piece.name}: ${state.name}` }))
);

/** Every file in a folder that exists. */
function files(folder: string): string[] {
  let names: string[];
  try {
    names = readdirSync(folder);
  } catch {
    return [];
  }
  return names.flatMap((name) => {
    const path = join(folder, name);
    return statSync(path).isDirectory() ? files(path) : [path];
  });
}

describe('where the art came from', () => {
  it('is written down for every piece, and for nothing that is not there', () => {
    // Pictures, sounds and fonts added later have to be listed too, by path.
    const media = [...files('src/components/office'), ...files('public/office')].filter(
      (path) => !/\.(tsx?|css|json|md)$/.test(path)
    );
    const pieces = [
      ...Object.keys(ALL_ART).map((name) => `character:${name}`),
      'drawPerson',
      ...Object.keys(furniture).filter((name) => name.startsWith('draw')),
      'letters',
      'font:Inter', // what everything else is written in, from app/layout.tsx
      ...media.map((path) => relative('.', path)),
    ];
    const listed = credits.flatMap((credit) => credit.pieces);
    expect([...listed].sort()).toEqual([...pieces].sort());
    expect(new Set(listed).size).toBe(listed.length);
  });

  it('says who made it, its source and its licence', () => {
    credits.forEach((credit) => {
      [credit.made_by, credit.source, credit.licence].forEach((text) =>
        expect(text.trim().length).toBeGreaterThan(10)
      );
    });
  });
});

describe('the characters', () => {
  it.each(Object.entries(ALL_ART))('have rows of one width, in known colours (%s)', (_name, rows) => {
    rows.forEach((row) => {
      expect(row).toHaveLength(PERSON_WIDTH);
      row.split('').forEach((letter) => {
        if (letter === '.' || letter === 'K') return;
        IDS.forEach((id) => expect({ ...FIXED, ...COLOURS[id] }).toHaveProperty(letter));
      });
    });
  });

  it('each have their own outline, without colour', () => {
    const outlines = IDS.map((id) => ALL_ART[id].join('\n').replace(/[^.\n]/g, '#'));
    expect(new Set(outlines).size).toBe(IDS.length);
  });

  it('have every state, which can be told apart when nothing moves', () => {
    IDS.forEach((id) => {
      const piece = PIECES.find((one) => one.name === PEOPLE[id])!;
      expect(piece.states).toHaveLength(POSES.length);
      const stills = piece.states.map((state) => JSON.stringify(drawn(state, 0)));
      expect(new Set(stills).size).toBe(POSES.length);
    });
  });
});

it('has a different bubble for each state, and none for idle', () => {
  const bubbles = POSES.map((pose) => {
    const draw = (ctx: Pixels) => furniture.drawBubble(ctx, { x: 0, y: 40 }, pose, 0);
    return JSON.stringify(drawn({ name: pose, draw }, 0));
  });
  expect(bubbles[POSES.indexOf('idle')]).toBe('[]');
  expect(new Set(bubbles).size).toBe(POSES.length);
});

describe('every piece', () => {
  it.each(everyState)('stays inside its box, in whole pixels ($title)', ({ piece, state }) => {
    for (const frame of FRAMES) {
      const rects = drawn(state, frame);
      expect(rects.length).toBeGreaterThan(0);
      const wrong = rects.filter(
        ([x, y, w, h]) =>
          ![x, y, w, h].every(Number.isInteger) ||
          Math.min(x, y, w, h) < 0 ||
          (!piece.background && (x + w > piece.w || y + h > piece.h))
      );
      expect(wrong).toEqual([]);
    }
  });

  it('is a background only if it is the wall and floor', () => {
    expect(PIECES.filter((piece) => piece.background).map((piece) => piece.name)).toEqual([
      'Wall and floor',
    ]);
  });

  it('uses only the palette and the characters’ own colours, and all of the palette', () => {
    const used = new Set(
      everyState.flatMap(({ state }) =>
        FRAMES.flatMap((frame) => drawn(state, frame).map((rect) => rect[4]))
      )
    );
    const palette = Object.values(PALETTE) as string[];
    const own = [FIXED, ...Object.values(COLOURS)].flatMap((colours) => Object.values(colours));
    expect(Array.from(used).filter((colour) => ![...palette, ...own].includes(colour))).toEqual([]);
    expect(palette.filter((colour) => !used.has(colour))).toEqual([]);
  });
});

it('has every letter, five pixels by seven', () => {
  expect(Object.keys(LETTERS).sort().join('')).toBe("'ABCDEFGHIJKLMNOPQRSTUVWXYZ");
  Object.values(LETTERS).forEach((rows) => {
    expect(rows).toHaveLength(7);
    rows.forEach((row) => expect(row >= 0 && row < 32).toBe(true));
  });
});

it('stays under its size limit', () => {
  // The source, which is larger than what people download.
  const code = files(HERE).filter((path) => /\.tsx?$/.test(path) && !path.includes('.test.'));
  expect(code.length).toBeGreaterThan(4);
  const size = code.reduce((sum, path) => sum + readFileSync(path).length, 0);
  expect(size).toBeLessThan(40_000);
});
