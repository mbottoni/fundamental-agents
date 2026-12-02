import { drawPerson } from './characters';
import * as draw from './furniture';
import type { PersonId, Pose } from './people';
import type { Pixels, Point } from './pixels';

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
