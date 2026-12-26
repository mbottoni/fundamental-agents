import React from 'react';

/** Our own letters, 5 pixels by 7. Each number is a row, read as five bits. */
export const LETTERS: Record<string, number[]> = {
  A: [14, 17, 17, 31, 17, 17, 17], B: [30, 17, 17, 30, 17, 17, 30], C: [15, 16, 16, 16, 16, 16, 15],
  D: [30, 17, 17, 17, 17, 17, 30], E: [31, 16, 16, 30, 16, 16, 31], F: [31, 16, 16, 30, 16, 16, 16],
  G: [15, 16, 16, 19, 17, 17, 15], H: [17, 17, 17, 31, 17, 17, 17], I: [31, 4, 4, 4, 4, 4, 31],
  J: [7, 1, 1, 1, 1, 17, 14], K: [17, 18, 20, 24, 20, 18, 17], L: [16, 16, 16, 16, 16, 16, 31],
  M: [17, 27, 21, 21, 17, 17, 17], N: [17, 25, 25, 21, 19, 19, 17], O: [14, 17, 17, 17, 17, 17, 14],
  P: [30, 17, 17, 30, 16, 16, 16], Q: [14, 17, 17, 17, 21, 18, 13], R: [30, 17, 17, 30, 20, 18, 17],
  S: [15, 16, 16, 14, 1, 1, 30], T: [31, 4, 4, 4, 4, 4, 4], U: [17, 17, 17, 17, 17, 17, 14],
  V: [17, 17, 17, 17, 10, 10, 4], W: [17, 17, 17, 21, 21, 27, 17], X: [17, 10, 10, 4, 10, 10, 17],
  Y: [17, 17, 10, 4, 4, 4, 4], Z: [31, 1, 2, 4, 8, 16, 31], "'": [4, 4, 8, 0, 0, 0, 0],
};

/**
 * Short titles only, in pixels. Screen readers get the real text. Anything
 * longer uses the normal font, which is easier to read.
 */
export default function PixelText({ text, size = 3 }: { text: string; size?: number }) {
  const letters = text.toUpperCase().split('');
  const path = letters
    .flatMap((letter, i) =>
      (LETTERS[letter] ?? []).flatMap((row, y) =>
        [0, 1, 2, 3, 4].filter((x) => row & (16 >> x)).map((x) => `M${i * 6 + x} ${y}h1v1h-1z`)
      )
    )
    .join('');
  const width = letters.length * 6 - 1;
  return (
    <>
      <span className="sr-only">{text}</span>
      <svg
        aria-hidden="true"
        viewBox={`0 0 ${width} 7`}
        // In rem, so that the browser's text size makes them larger too.
        width={`${(width * size) / 16}rem`}
        height={`${(7 * size) / 16}rem`}
        shapeRendering="crispEdges"
        // Not inline styles, which a strict policy blocks (#42).
        className="block h-auto max-w-full"
      >
        <path d={path} fill="currentColor" />
      </svg>
    </>
  );
}
