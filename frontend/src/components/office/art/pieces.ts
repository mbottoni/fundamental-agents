/** Every piece of art in every state, for the page that shows them and the tests. */
import { drawPerson, POSES, type PersonId, type Pose } from './characters';
import * as draw from './furniture';
import type { Pixels, Point } from './pixels';

export interface Piece {
  name: string;
  w: number;
  h: number;
  /** It fills the picture, and the canvas cuts off what does not fit. */
  background?: boolean;
  states: { name: string; draw: (ctx: Pixels, frame: number) => void }[];
}

export const PEOPLE: Record<PersonId, string> = {
  front: 'Receptionist',
  records: 'Records clerk',
  business: 'Business analyst',
  value: 'Valuation analyst',
  numbers: 'Numbers analyst',
  writer: 'Writer',
};

export const POSE_NAMES: Record<Pose, string> = {
  idle: 'Idle',
  working: 'Working',
  done: 'Finished',
  problem: 'Has a problem',
};

/** A person at their desk, or your own desk, which has nobody at it. */
export function drawDeskAndPerson(
  ctx: Pixels,
  id: PersonId | 'mine',
  at: Point,
  pose: Pose,
  frame: number
) {
  const mine = id === 'mine';
  draw.drawChair(ctx, at, mine);
  if (!mine) drawPerson(ctx, id, at.x, at.y, pose, frame);
  draw.drawDesk(ctx, at, mine);
  draw.drawTools(ctx, id, at, pose === 'working', frame);
  if (!mine) draw.drawBubble(ctx, at, pose, frame);
}

const AT_DESK = { x: 34, y: 40 };

const still = (name: string, w: number, h: number, drawIt: (ctx: Pixels) => void): Piece => ({
  name,
  w,
  h,
  states: [{ name: 'Still', draw: drawIt }],
});

export const PIECES: Piece[] = [
  ...(Object.keys(PEOPLE) as PersonId[]).map((id) => ({
    name: PEOPLE[id],
    w: 68,
    h: 70,
    states: POSES.map((pose) => ({
      name: POSE_NAMES[pose],
      draw: (ctx: Pixels, frame: number) => drawDeskAndPerson(ctx, id, AT_DESK, pose, frame),
    })),
  })),
  still('Your desk', 68, 70, (ctx) => drawDeskAndPerson(ctx, 'mine', AT_DESK, 'idle', 0)),
  {
    name: 'Folder on its cart',
    w: 32,
    h: 30,
    states: [false, true].map((moving) => ({
      name: moving ? 'Moving' : 'Still',
      draw: (ctx: Pixels, frame: number) => draw.drawCart(ctx, { x: 13, y: 24 }, frame, moving),
    })),
  },
  still('Light on whoever is working', 88, 64, (ctx) => draw.drawLight(ctx, { x: 44, y: 22 })),
  still('Filing cabinet', 50, 50, (ctx) => draw.drawCabinet(ctx, { x: 2, y: 2, w: 46, h: 46 })),
  still('Message board', 62, 42, (ctx) => draw.drawBoard(ctx, { x: 2, y: 2, w: 58, h: 38 })),
  still('Account office', 42, 54, (ctx) => draw.drawDoor(ctx, { x: 2, y: 2, w: 38, h: 50 })),
  ...[1, 2].map((seed) =>
    still(`Window ${seed}`, 56, 54, (ctx) =>
      draw.drawWindow(ctx, { x: 7, y: 5, w: 42, h: 38 }, seed)
    )
  ),
  still('Clock', 18, 18, (ctx) => draw.drawClock(ctx, { x: 9, y: 9 })),
  still('Plant', 28, 32, (ctx) => draw.drawPlant(ctx, { x: 13, y: 21 })),
  still('Sofa and coffee', 82, 52, (ctx) => draw.drawLounge(ctx, { x: 35, y: 28 })),
  still('Rug', 104, 18, (ctx) => draw.drawRunner(ctx, { x: 0, y: 0, w: 104, h: 18 })),
  {
    ...still('Wall and floor', 120, 96, (ctx) => {
      draw.drawWall(ctx, { w: 120, wall: 40 });
      draw.drawFloor(ctx, { w: 120, h: 96, wall: 40 });
    }),
    background: true,
  },
];
