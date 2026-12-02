/** The few ways in which the office is drawn. Everything is whole pixels. */

/** All that the art needs from a canvas. Tests give it something simpler. */
export type Pixels = Pick<CanvasRenderingContext2D, 'fillStyle' | 'fillRect'>;

export interface Point {
  x: number;
  y: number;
}
export interface Box extends Point {
  w: number;
  h: number;
}

export function rect(ctx: Pixels, x: number, y: number, w: number, h: number, colour: string) {
  ctx.fillStyle = colour;
  ctx.fillRect(Math.round(x), Math.round(y), w, h);
}

/** Every desk is this size. */
export const DESK = { w: 58, h: 24 };

/** A filled box with an outline, and its corners cut off. */
export function block(ctx: Pixels, { x, y, w, h }: Box, fill: string, ink: string) {
  rect(ctx, x + 1, y, w - 2, h, ink);
  rect(ctx, x, y + 1, w, h - 2, ink);
  rect(ctx, x + 1, y + 1, w - 2, h - 2, fill);
}

/** Every other pixel, as old games did to mix two colours. */
export function dither(ctx: Pixels, { x, y, w, h }: Box, colour: string, step = 2) {
  ctx.fillStyle = colour;
  for (let row = 0; row < h; row += 1) {
    for (let col = (row * (step / 2)) % step; col < w; col += step) ctx.fillRect(x + col, y + row, 1, 1);
  }
}

/** The same "random" numbers every time, so that the picture never changes. */
export function pattern(seed: number) {
  let n = seed;
  return () => {
    n = (n * 1103515245 + 12345) % 2147483648;
    return n / 2147483648;
  };
}
