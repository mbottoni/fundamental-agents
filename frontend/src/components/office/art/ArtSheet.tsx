'use client';

import React, { useEffect, useRef, useState } from 'react';
import { useReducedMotion } from '@/hooks/useReducedMotion';
import { Kit, Menu, Panel } from '../kit';
import { PALETTE } from './palette';
import { PIECES, type Piece } from './pieces';
import PixelText from './PixelText';

const SCALE = 3;
const FRAME_MS = 125;

function Picture({ piece, state, frame }: { piece: Piece; state: Piece['states'][number]; frame: number }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const ctx = canvas.current?.getContext('2d');
    if (!ctx) return;
    ctx.clearRect(0, 0, piece.w, piece.h);
    state.draw(ctx, frame);
  }, [piece, state, frame]);

  return (
    <figure>
      {/* Its caption says the same. */}
      <canvas
        ref={canvas}
        aria-hidden="true"
        width={piece.w}
        height={piece.h}
        style={{
          width: piece.w * SCALE,
          maxWidth: '100%',
          imageRendering: 'pixelated',
          background: PALETTE.floorLight,
        }}
      />
      <figcaption className="mt-1 text-sm">{state.name}</figcaption>
    </figure>
  );
}

/** Every piece of art in every state, for checking. It is not part of the office. */
export default function ArtSheet() {
  const reducedMotion = useReducedMotion();
  const [moving, setMoving] = useState(false);
  const [frame, setFrame] = useState(0);
  const runs = moving && !reducedMotion;

  useEffect(() => {
    if (!runs) {
      setFrame(0);
      return;
    }
    const timer = setInterval(() => setFrame((now) => now + 1), FRAME_MS);
    return () => clearInterval(timer);
  }, [runs]);

  return (
    <Kit>
      <main className="mx-auto max-w-6xl px-5 py-8">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <h1>
            <PixelText text="Office art" size={4} />
          </h1>
          <Menu
            label="Menu"
            align="right"
            current="/office/art"
            links={[
              { href: '/office/scene', label: 'Office scene' },
              { href: '/office/kit', label: 'Office kit' },
              { href: '/office/art', label: 'Office art' },
            ]}
          />
        </div>
        <p className="mt-4 max-w-2xl">
          Every piece of the office’s art, in every state. This page is only for checking it.
          Nobody here is doing any real work.
        </p>
        <label className="my-6 flex w-fit items-center gap-2 py-2 font-medium">
          <input
            type="checkbox"
            className="h-5 w-5"
            checked={moving}
            onChange={(e) => setMoving(e.target.checked)}
          />
          Show movement, unless this device asks for less
        </label>
        {PIECES.map((piece) => (
          <Panel key={piece.name} className="mb-8">
            <h2 className="mb-2 text-lg font-bold">{piece.name}</h2>
            <div className="flex flex-wrap gap-4">
              {piece.states.map((state) => (
                <Picture key={state.name} piece={piece} state={state} frame={frame} />
              ))}
            </div>
          </Panel>
        ))}
        <Panel>
          <h2 className="mb-2 text-lg font-bold">Letters</h2>
          <div className="space-y-3">
            <PixelText text="Abcdefghijklm" />
            <PixelText text="Nopqrstuvwxyz'" />
          </div>
        </Panel>
      </main>
    </Kit>
  );
}
