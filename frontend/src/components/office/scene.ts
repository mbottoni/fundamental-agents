/**
 * Draws the office. It only draws what it is given: it loads nothing, decides
 * nothing, and never makes up progress.
 */
import { drawPerson, type PersonId, type Pose } from './characters';
import { cartAt, DESK, type Box, type Layout, type Point } from './layout';
import type { Palette } from './palette';

type Ctx = CanvasRenderingContext2D;

export interface SceneState {
  poses: Record<PersonId, Pose>;
  /** Where the folder is. It is null when there is none. */
  cart: { from: PersonId; to: PersonId; part: number } | null;
}

function rect(ctx: Ctx, x: number, y: number, w: number, h: number, colour: string) {
  ctx.fillStyle = colour;
  ctx.fillRect(Math.round(x), Math.round(y), w, h);
}

/** A filled box with an outline, and its corners cut off. */
function block(ctx: Ctx, { x, y, w, h }: Box, fill: string, ink: string) {
  rect(ctx, x + 1, y, w - 2, h, ink);
  rect(ctx, x, y + 1, w, h - 2, ink);
  rect(ctx, x + 1, y + 1, w - 2, h - 2, fill);
}

/** Every other pixel, as old games did to mix two colours. */
function dither(ctx: Ctx, { x, y, w, h }: Box, colour: string, step = 2) {
  ctx.fillStyle = colour;
  for (let row = 0; row < h; row += 1) {
    for (let col = (row * (step / 2)) % step; col < w; col += step) ctx.fillRect(x + col, y + row, 1, 1);
  }
}

/** The same "random" numbers every time, so that the picture never changes. */
function pattern(seed: number) {
  let n = seed;
  return () => {
    n = (n * 1103515245 + 12345) % 2147483648;
    return n / 2147483648;
  };
}

function drawFloor(ctx: Ctx, l: Layout, p: Palette) {
  rect(ctx, 0, l.wall, l.w, l.h - l.wall, p.floor);
  const next = pattern(7);
  if (p.floorKind === 'boards') {
    // Long boards that run away from us. Across the room, they look like bricks.
    for (let x = 0, n = 0; x < l.w; x += 10, n += 1) {
      for (let y = l.wall - Math.floor(next() * 50); y < l.h; y += 64) {
        const top = Math.max(l.wall, y);
        if (next() > 0.5) rect(ctx, x, top, 10, Math.max(0, y + 64 - top), p.floorLight);
        rect(ctx, x, top, 10, 1, p.floorDark);
        // A little grain.
        rect(ctx, x + 3 + (n % 4), top + 12 + Math.floor(next() * 20), 1, 7, p.floorDark);
      }
      rect(ctx, x, l.wall, 1, l.h - l.wall, p.floorDark);
    }
  } else {
    const size = 12;
    for (let y = l.wall, row = 0; y < l.h; y += size, row += 1) {
      for (let x = 0, col = 0; x < l.w; x += size, col += 1) {
        if ((row + col) % 2) rect(ctx, x, y, size, size, p.floorLight);
        rect(ctx, x, y, 1, 1, p.floorDark);
      }
    }
  }
  // The wall's shadow.
  rect(ctx, 0, l.wall, l.w, 3, p.floorDark);
  dither(ctx, { x: 0, y: l.wall + 3, w: l.w, h: 3 }, p.floorDark);
}

function drawRunner(ctx: Ctx, box: Box, p: Palette) {
  rect(ctx, box.x, box.y, box.w, box.h, p.rugDark);
  rect(ctx, box.x + 1, box.y + 1, box.w - 2, box.h - 2, p.rug);
  if (box.w > box.h) {
    rect(ctx, box.x + 3, box.y + 3, box.w - 6, 1, p.rugLight);
    rect(ctx, box.x + 3, box.y + box.h - 4, box.w - 6, 1, p.rugLight);
    for (let x = box.x + 8; x < box.x + box.w - 8; x += 12) {
      const y = box.y + Math.floor(box.h / 2) - 1;
      rect(ctx, x, y, 4, 2, p.rugLight);
      rect(ctx, x + 1, y - 1, 2, 4, p.rugLight);
    }
  }
}

function drawWindow(ctx: Ctx, box: Box, p: Palette, seed: number) {
  block(ctx, { x: box.x - 3, y: box.y - 3, w: box.w + 6, h: box.h + 6 }, p.woodLight, p.ink);
  rect(ctx, box.x - 1, box.y - 1, box.w + 2, box.h + 2, p.ink);
  const third = Math.floor(box.h / 3);
  rect(ctx, box.x, box.y, box.w, third, p.skyTop);
  rect(ctx, box.x, box.y + third, box.w, third, p.skyMid);
  rect(ctx, box.x, box.y + third * 2, box.w, box.h - third * 2, p.skyLow);
  dither(ctx, { x: box.x, y: box.y + third - 2, w: box.w, h: 4 }, p.skyMid);
  dither(ctx, { x: box.x, y: box.y + third * 2 - 2, w: box.w, h: 4 }, p.skyLow);

  const next = pattern(seed);
  if (seed === 1) {
    const sun = { x: box.x + box.w - 13, y: box.y + 4 };
    rect(ctx, sun.x + 1, sun.y, 6, 8, p.sun);
    rect(ctx, sun.x, sun.y + 1, 8, 6, p.sun);
  } else {
    const x = box.x + 3 + next() * (box.w - 18);
    rect(ctx, x, box.y + 8, 11, 2, p.sun);
    rect(ctx, x + 3, box.y + 6, 5, 2, p.sun);
  }
  for (let x = box.x; x < box.x + box.w; ) {
    const w = Math.min(5 + Math.floor(next() * 5), box.x + box.w - x);
    const h = 6 + Math.floor(next() * (box.h / 2.4));
    rect(ctx, x, box.y + box.h - h, w, h, p.city);
    for (let y = box.y + box.h - h + 2; y < box.y + box.h - 1; y += 3) {
      for (let lit = x + 1; lit < x + w - 1; lit += 2) if (next() > 0.5) rect(ctx, lit, y, 1, 1, p.cityLit);
    }
    x += w;
  }
  // The bars, and the light on the glass.
  rect(ctx, box.x + Math.floor(box.w / 2) - 1, box.y, 2, box.h, p.woodLight);
  rect(ctx, box.x, box.y + Math.floor(box.h / 2), box.w, 2, p.woodLight);
  for (let i = 0; i < 6; i += 1) rect(ctx, box.x + 3 + i, box.y + 8 - i, 1, 1, p.sun);
  block(ctx, { x: box.x - 5, y: box.y + box.h + 2, w: box.w + 10, h: 5 }, p.wood, p.ink);
}

function drawCabinet(ctx: Ctx, box: Box, p: Palette) {
  const each = Math.floor(box.w / 2);
  [0, 1].forEach((n) => {
    const x = box.x + n * each;
    block(ctx, { x, y: box.y, w: each, h: box.h }, p.metal, p.ink);
    rect(ctx, x + 1, box.y + 1, each - 2, 2, p.metalLight);
    rect(ctx, x + each - 3, box.y + 3, 2, box.h - 4, p.metalDark);
    for (let y = box.y + 5; y < box.y + box.h - 8; y += 13) {
      rect(ctx, x + 2, y, each - 5, 11, p.metalDark);
      rect(ctx, x + 3, y, each - 7, 10, p.metalLight);
      rect(ctx, x + 3, y + 1, each - 7, 9, p.metal);
      rect(ctx, x + Math.floor(each / 2) - 3, y + 2, 5, 3, p.paper);
      rect(ctx, x + Math.floor(each / 2) - 3, y + 7, 5, 1, p.ink);
    }
  });
}

function drawBoard(ctx: Ctx, box: Box, p: Palette) {
  block(ctx, box, p.woodDark, p.ink);
  rect(ctx, box.x + 3, box.y + 3, box.w - 6, box.h - 6, '#c99a62');
  dither(ctx, { x: box.x + 3, y: box.y + 3, w: box.w - 6, h: box.h - 6 }, '#b78650', 4);
  const notes: [number, number, number, number, string][] = [
    [6, 6, 12, 11, p.paper], [21, 8, 10, 13, '#ffd866'], [7, 21, 13, 10, '#9fd8e8'], [23, 24, 11, 8, p.paper],
  ];
  if (box.w > 50) notes.push([37, 6, 14, 12, '#f5a3b5'], [38, 22, 12, 10, p.paper]);
  notes.forEach(([x, y, w, h, colour]) => {
    rect(ctx, box.x + x + 1, box.y + y + 1, w, h, '#8a6038');
    rect(ctx, box.x + x, box.y + y, w, h, colour);
    for (let line = 4; line < h - 1; line += 2) rect(ctx, box.x + x + 2, box.y + y + line, w - 4 - (line % 4), 1, '#7d7a8c');
    rect(ctx, box.x + x + Math.floor(w / 2), box.y + y - 1, 2, 2, p.red);
  });
}

function drawDoor(ctx: Ctx, box: Box, p: Palette) {
  block(ctx, box, p.woodDark, p.ink);
  rect(ctx, box.x + 3, box.y + 3, box.w - 6, box.h - 4, p.ink);
  rect(ctx, box.x + 4, box.y + 4, box.w - 8, box.h - 5, p.wood);
  rect(ctx, box.x + 4, box.y + 4, 1, box.h - 5, p.woodLight);
  const glass = { x: box.x + 8, y: box.y + 8, w: box.w - 16, h: 16 };
  rect(ctx, glass.x - 1, glass.y - 1, glass.w + 2, glass.h + 2, p.ink);
  rect(ctx, glass.x, glass.y, glass.w, glass.h, p.glow);
  // Someone's outline on the glass, as a sign.
  const middle = glass.x + Math.floor(glass.w / 2);
  rect(ctx, middle - 2, glass.y + 3, 4, 4, p.ink);
  rect(ctx, middle - 4, glass.y + 9, 8, 7, p.ink);
  rect(ctx, box.x + 8, box.y + 29, box.w - 16, box.h - 35, p.woodDark);
  rect(ctx, box.x + 9, box.y + 30, box.w - 18, box.h - 37, p.wood);
  rect(ctx, box.x + box.w - 8, box.y + 26, 2, 3, p.yellow);
}

function drawClock(ctx: Ctx, at: Point, p: Palette) {
  rect(ctx, at.x - 4, at.y - 7, 8, 14, p.ink);
  rect(ctx, at.x - 7, at.y - 4, 14, 8, p.ink);
  rect(ctx, at.x - 6, at.y - 6, 12, 12, p.ink);
  rect(ctx, at.x - 4, at.y - 5, 8, 10, p.paper);
  rect(ctx, at.x - 5, at.y - 4, 10, 8, p.paper);
  // Always ten past ten: it is only a picture, and must not look like a time.
  rect(ctx, at.x - 1, at.y - 1, 2, 2, p.ink);
  for (let i = 1; i < 4; i += 1) {
    rect(ctx, at.x - 1 - i, at.y - 1 - Math.floor(i / 2), 1, 1, p.ink);
    rect(ctx, at.x + i, at.y - 1 - i, 1, 1, p.red);
  }
}

function drawPlant(ctx: Ctx, at: Point, p: Palette) {
  rect(ctx, at.x - 6, at.y + 5, 13, 2, p.floorDark);
  const leaves: [number, number, number, number][] = [
    [-1, -18, 3, 16], [-6, -13, 4, 8], [4, -14, 4, 9], [-9, -8, 5, 4], [6, -8, 5, 4], [-4, -16, 3, 8], [2, -17, 3, 9],
  ];
  leaves.forEach(([x, y, w, h]) => rect(ctx, at.x + x - 1, at.y + y - 1, w + 2, h + 2, p.ink));
  leaves.forEach(([x, y, w, h], i) => {
    rect(ctx, at.x + x, at.y + y, w, h, i % 2 ? p.leaf : p.leafDark);
    rect(ctx, at.x + x, at.y + y, 1, h - 1, p.leaf);
  });
  block(ctx, { x: at.x - 6, y: at.y - 4, w: 13, h: 10 }, p.red, p.ink);
  rect(ctx, at.x - 5, at.y - 3, 11, 2, '#ff8a70');
}

function drawLounge(ctx: Ctx, at: Point, p: Palette) {
  // A sofa, a low table, and the coffee machine.
  rect(ctx, at.x - 30, at.y + 13, 62, 3, p.floorDark);
  block(ctx, { x: at.x - 28, y: at.y - 20, w: 44, h: 18 }, p.chair, p.ink);
  rect(ctx, at.x - 26, at.y - 18, 40, 2, p.rugLight);
  block(ctx, { x: at.x - 32, y: at.y - 13, w: 9, h: 22 }, p.chairDark, p.ink);
  block(ctx, { x: at.x + 11, y: at.y - 13, w: 9, h: 22 }, p.chairDark, p.ink);
  block(ctx, { x: at.x - 24, y: at.y - 6, w: 18, h: 12 }, p.chair, p.ink);
  block(ctx, { x: at.x - 7, y: at.y - 6, w: 19, h: 12 }, p.chair, p.ink);
  rect(ctx, at.x - 23, at.y - 5, 16, 2, p.rugLight);
  rect(ctx, at.x - 6, at.y - 5, 17, 2, p.rugLight);
  block(ctx, { x: at.x - 22, y: at.y + 9, w: 32, h: 7 }, p.woodLight, p.ink);
  rect(ctx, at.x - 20, at.y + 16, 3, 5, p.ink);
  rect(ctx, at.x + 5, at.y + 16, 3, 5, p.ink);
  rect(ctx, at.x - 14, at.y + 7, 8, 3, p.paper);
  rect(ctx, at.x - 14, at.y + 9, 8, 1, p.blue);

  block(ctx, { x: at.x + 26, y: at.y - 8, w: 18, h: 26 }, p.wood, p.ink);
  rect(ctx, at.x + 27, at.y - 7, 16, 2, p.woodLight);
  block(ctx, { x: at.x + 28, y: at.y - 25, w: 14, h: 18 }, p.metal, p.ink);
  rect(ctx, at.x + 29, at.y - 24, 12, 3, p.metalLight);
  rect(ctx, at.x + 30, at.y - 19, 10, 9, p.ink);
  rect(ctx, at.x + 38, at.y - 23, 2, 1, p.red);
  rect(ctx, at.x + 33, at.y - 14, 4, 4, p.paper);
}

function drawChair(ctx: Ctx, at: Point, p: Palette, empty: boolean) {
  const top = at.y - (empty ? 14 : 17);
  block(ctx, { x: at.x - 12, y: top, w: 24, h: 20 }, p.chairDark, p.ink);
  rect(ctx, at.x - 10, top + 2, 20, 16, p.chair);
  rect(ctx, at.x - 9, top + 2, 18, 1, p.rugLight);
  if (empty) {
    rect(ctx, at.x - 1, top + 5, 2, 9, p.chairDark);
    rect(ctx, at.x - 7, top + 9, 14, 1, p.chairDark);
  }
}

function drawDesk(ctx: Ctx, at: Point, p: Palette, mine: boolean) {
  const x = at.x - DESK.w / 2;
  const top = mine ? p.rugLight : p.woodLight;
  rect(ctx, x + 3, at.y + DESK.h - 1, DESK.w - 4, 4, p.floorDark);
  block(ctx, { x: x + 2, y: at.y + 7, w: DESK.w - 4, h: DESK.h - 7 }, p.wood, p.ink);
  rect(ctx, x + 3, at.y + 10, DESK.w - 6, 1, p.woodDark);
  rect(ctx, x + 3, at.y + DESK.h - 3, DESK.w - 6, 2, p.woodDark);
  block(ctx, { x, y: at.y, w: DESK.w, h: 10 }, top, p.ink);
  rect(ctx, x + 1, at.y + 7, DESK.w - 2, 2, mine ? p.rug : p.wood);
  rect(ctx, x + 2, at.y + 1, DESK.w - 4, 1, p.paperDark);
}

/** What is on each desk, which also shows what the person does. */
function drawTools(ctx: Ctx, id: PersonId | 'mine', at: Point, p: Palette, busy: boolean, frame: number) {
  const left = at.x - DESK.w / 2 + 3;
  const right = at.x + DESK.w / 2 - 3;
  const y = at.y + 5;
  const step = busy ? frame % 4 : 0;

  if (id === 'front') {
    // A bell, and a telephone.
    rect(ctx, left, y, 11, 2, p.ink);
    rect(ctx, left + 1, y - 4, 9, 4, p.ink);
    rect(ctx, left + 2, y - 4, 7, 4, p.yellow);
    rect(ctx, left + 4, y - 7 + (step % 2), 3, 3, p.ink);
    rect(ctx, left + 3, y - 3, 1, 2, '#fff8d0');
    block(ctx, { x: right - 13, y: y - 5, w: 12, h: 7 }, p.red, p.ink);
    block(ctx, { x: right - 15, y: y - 8, w: 16, h: 4 }, p.red, p.ink);
    rect(ctx, right - 9, y - 3, 4, 3, p.paper);
  } else if (id === 'records') {
    // Two piles of filings. The one on the right is ready.
    const pile = busy ? 3 + Math.floor((frame % 12) / 4) : 4;
    for (let n = 0; n < 5; n += 1) {
      rect(ctx, left + (n % 2), y - n * 2 - 1, 13, 3, p.ink);
      rect(ctx, left + (n % 2) + 1, y - n * 2, 11, 1, n % 2 ? p.paper : p.folder);
    }
    for (let n = 0; n < pile; n += 1) {
      rect(ctx, right - 13 - (n % 2), y - n * 2 - 1, 13, 3, p.ink);
      rect(ctx, right - 12 - (n % 2), y - n * 2, 11, 1, n % 2 ? p.folder : p.paper);
    }
  } else if (id === 'business') {
    // A chart on a stand. It is only a picture, so its bars mean nothing.
    block(ctx, { x: left - 1, y: y - 16, w: 18, h: 15 }, p.paper, p.ink);
    rect(ctx, left + 7, y - 1, 2, 3, p.ink);
    [4, 7, 5, 9].forEach((h, n) => {
      const grow = busy ? ((frame + n) % 4) - 1 : 0;
      rect(ctx, left + 2 + n * 3, y - 4 - h - grow, 2, h + grow, [p.blue, p.green, p.yellow, p.red][n]);
    });
    rect(ctx, left + 1, y - 4, 14, 1, p.ink);
    rect(ctx, right - 10, y - 5, 8, 7, p.ink);
    rect(ctx, right - 9, y - 4, 6, 5, p.blue);
    rect(ctx, right - 3, y - 3, 3, 4, p.ink);
    if (busy) rect(ctx, right - 7, y - 8 - (step % 3), 1, 2, p.paper);
  } else if (id === 'value') {
    // A balance, which tips as it weighs.
    const tip = busy ? [0, 1, 0, -1][step] : 0;
    rect(ctx, left + 1, y, 13, 2, p.ink);
    rect(ctx, left + 7, y - 13, 2, 13, p.yellow);
    rect(ctx, left + 6, y - 15, 4, 3, p.ink);
    rect(ctx, left, y - 12 + tip, 8, 1, p.yellow);
    rect(ctx, left + 8, y - 12 - tip, 8, 1, p.yellow);
    [[left, tip], [left + 12, -tip]].forEach(([x, down]) => {
      rect(ctx, x + 1, y - 11 + down, 1, 4, p.ink);
      rect(ctx, x - 1, y - 7 + down, 6, 2, p.ink);
      rect(ctx, x, y - 7 + down, 4, 1, p.yellow);
    });
    [0, 1, 2].forEach((n) => {
      rect(ctx, right - 11, y - n * 3 - 1, 9, 3, p.ink);
      rect(ctx, right - 10, y - n * 3 - 1, 7, 2, p.yellow);
    });
  } else if (id === 'numbers') {
    // A calculator with a roll of paper, and an abacus.
    const roll = busy ? 4 + (frame % 5) : 5;
    rect(ctx, left + 3, y - 10 - roll, 9, roll + 3, p.ink);
    rect(ctx, left + 4, y - 9 - roll, 7, roll + 1, p.paper);
    for (let n = 1; n < roll; n += 2) rect(ctx, left + 5, y - 9 - roll + n, 4, 1, p.metalDark);
    block(ctx, { x: left, y: y - 9, w: 15, h: 11 }, p.metalLight, p.ink);
    rect(ctx, left + 2, y - 7, 11, 3, busy && step % 2 ? p.yellow : p.screen);
    for (let n = 0; n < 8; n += 1) rect(ctx, left + 2 + (n % 4) * 3, y - 3 + Math.floor(n / 4) * 2, 2, 1, n === 7 ? p.red : p.metalDark);
    block(ctx, { x: right - 15, y: y - 11, w: 15, h: 13 }, p.woodDark, p.ink);
    rect(ctx, right - 13, y - 9, 11, 9, p.paper);
    [0, 1, 2].forEach((row) => {
      rect(ctx, right - 13, y - 8 + row * 3, 11, 1, p.ink);
      [0, 1, 2].forEach((n) => {
        const slide = busy && (frame + row) % 3 === n ? 2 : 0;
        rect(ctx, right - 12 + n * 3 + slide, y - 9 + row * 3, 2, 2, [p.red, p.blue, p.green][row]);
      });
    });
  } else if (id === 'writer') {
    // A typewriter, and a pile of finished pages.
    const up = busy ? frame % 6 : 2;
    const slide = busy ? (frame % 4) - 1 : 0;
    rect(ctx, left + 3 + slide, y - 12 - up, 11, 8 + up, p.ink);
    rect(ctx, left + 4 + slide, y - 11 - up, 9, 7 + up, p.paper);
    for (let n = 0; n < up + 2; n += 2) rect(ctx, left + 6 + slide, y - 9 - up + n, 5 - (n % 3), 1, p.metalDark);
    rect(ctx, left + slide, y - 6, 17, 3, p.ink);
    block(ctx, { x: left, y: y - 4, w: 17, h: 7 }, p.blue, p.ink);
    for (let n = 0; n < 5; n += 1) rect(ctx, left + 2 + n * 3, y - 2 + (busy && n === frame % 5 ? 1 : 0), 2, 2, p.paper);
    [0, 1, 2].forEach((n) => {
      rect(ctx, right - 13 + n, y - 1 - n * 2, 12, 3, p.ink);
      rect(ctx, right - 12 + n, y - 1 - n * 2, 10, 2, n === 1 ? p.paperDark : p.paper);
    });
  } else {
    // Your own desk: a laptop, a mug and a padlock, because it is private.
    block(ctx, { x: at.x - 11, y: y - 14, w: 22, h: 15 }, p.metalDark, p.ink);
    rect(ctx, at.x - 9, y - 12, 18, 11, p.screen);
    rect(ctx, at.x - 7, y - 10, 9, 1, p.ink);
    rect(ctx, at.x - 7, y - 7, 13, 1, p.ink);
    rect(ctx, at.x - 7, y - 4, 6, 1, p.ink);
    rect(ctx, at.x - 13, y, 26, 3, p.ink);
    rect(ctx, at.x - 12, y, 24, 2, p.metalLight);
    block(ctx, { x: right - 10, y: y - 5, w: 10, h: 8 }, p.yellow, p.ink);
    rect(ctx, right - 9, y - 9, 8, 5, p.ink);
    rect(ctx, right - 7, y - 7, 4, 3, p.floor);
    rect(ctx, right - 6, y - 3, 2, 3, p.ink);
    block(ctx, { x: left, y: y - 6, w: 8, h: 8 }, p.red, p.ink);
    rect(ctx, left + 2, y - 5, 4, 1, '#ffb0a0');
  }
}

/** A round pool of light on the floor, so that it is clear who is working. */
function drawLight(ctx: Ctx, at: Point, p: Palette) {
  const middle = at.y + DESK.h / 2 - 2;
  ctx.fillStyle = p.glow;
  for (let y = -30; y <= 30; y += 1) {
    for (let x = -42; x <= 42; x += 1) {
      const far = (x / 42) ** 2 + (y / 30) ** 2;
      const even = (x + y) % 2 === 0;
      // Full in the middle, every other pixel further out, then one in four.
      if (far < 0.62 ? even : far < 1 && even && x % 2 === 0) ctx.fillRect(at.x + x, middle + y, 1, 1);
    }
  }
}

function drawBubble(ctx: Ctx, at: Point, p: Palette, pose: Pose, frame: number) {
  if (pose === 'idle') return;
  const x = at.x + 13;
  const y = at.y - 36;
  block(ctx, { x, y, w: 17, h: 13 }, p.paper, p.ink);
  rect(ctx, x + 2, y + 12, 5, 2, p.ink);
  rect(ctx, x + 3, y + 11, 3, 2, p.paper);
  rect(ctx, x + 1, y + 14, 2, 2, p.ink);
  if (pose === 'working') {
    [0, 1, 2].forEach((n) => rect(ctx, x + 3 + n * 4, y + 6 - (Math.floor(frame / 2) % 3 === n ? 2 : 0), 3, 3, p.ink));
  } else if (pose === 'done') {
    [[3, 6], [4, 7], [5, 8], [6, 9], [7, 8], [8, 7], [9, 6], [10, 5], [11, 4], [12, 3]].forEach(([dx, dy]) =>
      rect(ctx, x + dx, y + dy - 1, 2, 2, '#2c8a4a')
    );
  } else {
    rect(ctx, x + 7, y + 2, 3, 5, '#c9342c');
    rect(ctx, x + 7, y + 8, 3, 3, '#c9342c');
  }
}

function drawCart(ctx: Ctx, at: Point, p: Palette, frame: number, moving: boolean) {
  const bump = moving ? frame % 2 : 0;
  rect(ctx, at.x - 10, at.y + 1, 22, 2, p.rugDark);
  const y = at.y - 11 - bump;
  // The folder, on a small delivery cart.
  rect(ctx, at.x - 7, y - 9, 15, 10, p.ink);
  rect(ctx, at.x - 6, y - 8, 6, 2, p.folderDark);
  rect(ctx, at.x - 6, y - 6, 13, 6, p.folder);
  rect(ctx, at.x - 4, y - 4, 7, 1, p.paper);
  block(ctx, { x: at.x - 10, y, w: 21, h: 8 }, p.metal, p.ink);
  rect(ctx, at.x - 9, y + 1, 19, 2, p.metalLight);
  rect(ctx, at.x + 10, y - 6, 2, 9, p.ink);
  rect(ctx, at.x + 10, y - 7, 5, 2, p.ink);
  [-8, 4].forEach((x) => {
    rect(ctx, at.x + x, at.y - 4, 6, 5, p.ink);
    rect(ctx, at.x + x + (moving && frame % 2 ? 3 : 1), at.y - 3, 2, 2, p.metalLight);
  });
}

/** What never moves. It is drawn once, and kept. */
export function drawRoom(ctx: Ctx, l: Layout, p: Palette) {
  rect(ctx, 0, 0, l.w, l.wall, p.wall);
  rect(ctx, 0, 0, l.w, 3, p.wallDark);
  for (let x = 0; x < l.w; x += 12) rect(ctx, x, 3, 1, l.wall - 3, p.wallLight);
  dither(ctx, { x: 0, y: 3, w: l.w, h: 3 }, p.wallDark);
  rect(ctx, 0, l.wall - 8, l.w, 8, p.wallDark);
  rect(ctx, 0, l.wall - 8, l.w, 1, p.ink);
  rect(ctx, 0, l.wall - 3, l.w, 3, p.trim);
  rect(ctx, 0, l.wall - 1, l.w, 1, p.ink);
  drawFloor(ctx, l, p);
  l.runners.forEach((box) => drawRunner(ctx, box, p));
  l.windows.forEach((box, i) => drawWindow(ctx, box, p, i + 1));
  drawDoor(ctx, l.places.account, p);
  drawBoard(ctx, l.places.board, p);
  drawCabinet(ctx, l.places.cabinet, p);
  drawClock(ctx, l.clock, p);
}

/** Everything that can move, from the back of the room to the front. */
export function drawScene(ctx: Ctx, l: Layout, p: Palette, state: SceneState, frame: number) {
  const things: { y: number; draw: () => void }[] = [];
  (Object.keys(l.desks) as (PersonId | 'mine')[]).forEach((id) => {
    const at = l.desks[id];
    const pose = id === 'mine' ? 'idle' : state.poses[id];
    things.push({
      y: at.y + DESK.h,
      draw: () => {
        drawChair(ctx, at, p, id === 'mine');
        if (id !== 'mine') drawPerson(ctx, id, at.x, at.y, pose, frame, p.ink);
        drawDesk(ctx, at, p, id === 'mine');
        drawTools(ctx, id, at, p, pose === 'working', frame);
        if (id !== 'mine') drawBubble(ctx, at, p, pose, frame);
      },
    });
  });
  l.plants.forEach((at) => things.push({ y: at.y + 6, draw: () => drawPlant(ctx, at, p) }));
  const { lounge } = l;
  if (lounge) things.push({ y: lounge.y + 20, draw: () => drawLounge(ctx, lounge, p) });
  if (state.cart) {
    const { from, to, part } = state.cart;
    const at = cartAt(l, from, to, part);
    things.push({ y: at.y, draw: () => drawCart(ctx, at, p, frame, part > 0 && part < 1) });
  }
  // On the floor, so under everything.
  (Object.keys(state.poses) as PersonId[]).forEach((id) => {
    if (state.poses[id] === 'working') drawLight(ctx, l.desks[id], p);
  });
  things.sort((a, b) => a.y - b.y).forEach((thing) => thing.draw());
}
