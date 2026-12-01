/** Where everything is, in the office's own pixels. */
import type { PersonId } from './characters';

export type WallId = 'cabinet' | 'board' | 'account';
export type DeskId = PersonId | 'mine';
export type PlaceId = DeskId | WallId;

export interface Point {
  x: number;
  y: number;
}
export interface Box extends Point {
  w: number;
  h: number;
}

export interface Layout {
  name: 'wide' | 'phone';
  w: number;
  h: number;
  wall: number;
  /** The middle of each desk, and the top of it. */
  desks: Record<DeskId, Point>;
  places: Record<WallId, Box>;
  windows: Box[];
  clock: Point;
  plants: Point[];
  lounge: Point | null;
  runners: Box[];
  /** Where the delivery cart stops for each person. */
  stops: Record<PersonId, Point>;
  /** The way between two rows. Null when all the stops are in one. */
  aisle: number | null;
}

export const DESK = { w: 58, h: 24 };

const stops = (y: (id: PersonId) => number, desks: Record<DeskId, Point>) =>
  Object.fromEntries(
    (['front', 'records', 'business', 'value', 'numbers', 'writer'] as PersonId[]).map((id) => [
      id,
      { x: desks[id].x, y: y(id) },
    ])
  ) as Record<PersonId, Point>;

const wideDesks: Record<DeskId, Point> = {
  records: { x: 62, y: 96 },
  business: { x: 149, y: 96 },
  value: { x: 236, y: 96 },
  numbers: { x: 323, y: 96 },
  front: { x: 62, y: 182 },
  mine: { x: 149, y: 182 },
  writer: { x: 323, y: 182 },
};

const phoneDesks: Record<DeskId, Point> = {
  records: { x: 45, y: 96 },
  business: { x: 131, y: 96 },
  value: { x: 45, y: 174 },
  numbers: { x: 131, y: 174 },
  mine: { x: 45, y: 252 },
  writer: { x: 131, y: 252 },
  front: { x: 88, y: 330 },
};

export const LAYOUTS: Record<Layout['name'], Layout> = {
  wide: {
    name: 'wide',
    w: 384,
    h: 216,
    wall: 62,
    desks: wideDesks,
    places: {
      cabinet: { x: 10, y: 22, w: 46, h: 46 },
      board: { x: 164, y: 10, w: 58, h: 38 },
      account: { x: 330, y: 12, w: 38, h: 52 },
    },
    windows: [
      { x: 68, y: 10, w: 40, h: 36 },
      { x: 114, y: 10, w: 40, h: 36 },
      { x: 232, y: 10, w: 40, h: 36 },
      { x: 278, y: 10, w: 40, h: 36 },
    ],
    clock: { x: 33, y: 11 },
    plants: [
      { x: 372, y: 84 },
      { x: 11, y: 146 },
      { x: 372, y: 206 },
    ],
    lounge: { x: 236, y: 186 },
    runners: [{ x: 22, y: 133, w: 340, h: 18 }],
    stops: stops(() => 147, wideDesks),
    aisle: null,
  },
  phone: {
    name: 'phone',
    w: 176,
    h: 362,
    wall: 60,
    desks: phoneDesks,
    places: {
      cabinet: { x: 4, y: 22, w: 32, h: 44 },
      board: { x: 66, y: 10, w: 44, h: 38 },
      account: { x: 138, y: 12, w: 34, h: 50 },
    },
    windows: [
      { x: 40, y: 14, w: 20, h: 30 },
      { x: 114, y: 14, w: 20, h: 30 },
    ],
    clock: { x: 20, y: 11 },
    plants: [
      { x: 14, y: 350 },
      { x: 162, y: 350 },
    ],
    lounge: null,
    runners: [
      { x: 80, y: 130, w: 16, h: 170 },
      { x: 6, y: 130, w: 164, h: 14 },
      { x: 6, y: 208, w: 164, h: 14 },
      { x: 6, y: 286, w: 164, h: 14 },
    ],
    stops: stops(
      (id) => ({ records: 143, business: 143, value: 221, numbers: 221, writer: 299, front: 299 })[id],
      phoneDesks
    ),
    aisle: 88,
  },
};

/** The part of the picture that belongs to a place, for its button. */
export function buttonFor(layout: Layout, id: PlaceId): Box {
  if (id === 'cabinet' || id === 'board' || id === 'account') return layout.places[id];
  const desk = layout.desks[id];
  return { x: desk.x - DESK.w / 2, y: desk.y - 18, w: DESK.w, h: DESK.h + 20 };
}

/** Where the cart is, part of the way (0 to 1) between two people. */
export function cartAt(layout: Layout, from: PersonId, to: PersonId, part: number): Point {
  const a = layout.stops[from];
  const b = layout.stops[to];
  const path =
    layout.aisle === null || a.y === b.y
      ? [a, b]
      : [a, { x: layout.aisle, y: a.y }, { x: layout.aisle, y: b.y }, b];
  const lengths = path.slice(1).map((p, i) => Math.abs(p.x - path[i].x) + Math.abs(p.y - path[i].y));
  let left = Math.min(1, Math.max(0, part)) * lengths.reduce((sum, n) => sum + n, 0);
  for (let i = 0; i < lengths.length; i += 1) {
    if (left <= lengths[i] && lengths[i] > 0) {
      const along = left / lengths[i];
      return {
        x: Math.round(path[i].x + (path[i + 1].x - path[i].x) * along),
        y: Math.round(path[i].y + (path[i + 1].y - path[i].y) * along),
      };
    }
    left -= lengths[i];
  }
  return b;
}
