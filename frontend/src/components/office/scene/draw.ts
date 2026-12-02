/**
 * Draws the office. It only draws what it is given: it loads nothing, decides
 * nothing, and never makes up progress.
 */
import { drawDeskAndPerson } from '../art/desk';
import * as art from '../art/furniture';
import { PERSON_IDS, type PersonId, type Pose } from '../art/people';
import { DESK, type Pixels } from '../art/pixels';
import { cartAt, type DeskId, type Layout } from './layout';

export interface SceneState {
  poses: Record<PersonId, Pose>;
  /** The folder, and how far along it is (0 to 1). Null when there is none. */
  cart: { from: PersonId; to: PersonId; part: number } | null;
}

/** What never moves. It is drawn once, and kept. */
export function drawRoom(ctx: Pixels, l: Layout) {
  art.drawWall(ctx, l);
  art.drawFloor(ctx, l);
  l.runners.forEach((box) => art.drawRunner(ctx, box));
  l.windows.forEach((box, i) => art.drawWindow(ctx, box, i + 1));
  art.drawDoor(ctx, l.places.account);
  art.drawBoard(ctx, l.places.board);
  art.drawCabinet(ctx, l.places.cabinet);
  art.drawClock(ctx, l.clock);
}

/** Everything that can move, from the back of the room to the front. */
export function drawScene(ctx: Pixels, l: Layout, { poses, cart }: SceneState, frame: number) {
  // On the floor, so under everything else.
  PERSON_IDS.forEach((id) => poses[id] === 'working' && art.drawLight(ctx, l.desks[id]));

  const things: { y: number; draw: () => void }[] = [];
  (Object.keys(l.desks) as DeskId[]).forEach((id) => {
    const at = l.desks[id];
    const pose = id === 'mine' ? 'idle' : poses[id];
    things.push({ y: at.y + DESK.h, draw: () => drawDeskAndPerson(ctx, id, at, pose, frame) });
  });
  l.plants.forEach((at) => things.push({ y: at.y + 6, draw: () => art.drawPlant(ctx, at) }));
  const { lounge } = l;
  if (lounge) things.push({ y: lounge.y + 20, draw: () => art.drawLounge(ctx, lounge) });
  if (cart) {
    const at = cartAt(l, cart.from, cart.to, cart.part);
    const moving = cart.part > 0 && cart.part < 1;
    things.push({ y: at.y, draw: () => art.drawCart(ctx, at, frame, moving) });
  }
  // Or the cart would cover the bubble of someone in front of it.
  things.sort((a, b) => a.y - b.y).forEach((thing) => thing.draw());
}
