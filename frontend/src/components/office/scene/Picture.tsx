'use client';

import React, { useEffect, useRef } from 'react';
import type { PersonId, Pose } from '../art/people';
import { drawRoom, drawScene } from './draw';
import type { Layout } from './layout';
import styles from './scene.module.css';

/** Old games drew few pictures a second, and this is also kind to batteries. */
const FRAME_MS = 125;

export interface PictureProps {
  layout: Layout;
  still: boolean;
  poses: Record<PersonId, Pose>;
  folder: { from: PersonId; to: PersonId } | null;
  /** How long the folder takes to get there. */
  moveMs: number;
}

/**
 * The office's picture. It is a download of its own, with all the art, so the
 * rest of the office must never import it directly.
 */
export default function Picture({ layout, still, poses, folder, moveMs }: PictureProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  // When the folder last set off, so that a change of pose or of layout does
  // not send it back to the start.
  const setOff = useRef({ key: '', at: 0 });
  // Text, because the page may make new objects that say the same.
  const state = JSON.stringify({ poses, folder });

  useEffect(() => {
    const canvas = canvasRef.current;
    const ctx = canvas?.getContext('2d');
    const room = document.createElement('canvas');
    room.width = layout.w;
    room.height = layout.h;
    const roomCtx = room.getContext('2d');
    if (!ctx || !roomCtx) return; // the buttons still work
    drawRoom(roomCtx, layout);

    const now: Pick<PictureProps, 'poses' | 'folder'> = JSON.parse(state);
    const key = now.folder ? `${now.folder.from}-${now.folder.to}` : '';
    if (setOff.current.key !== key) setOff.current = { key, at: performance.now() };

    const draw = (time: number, frame: number) => {
      const part = still ? 1 : Math.min(1, Math.max(0, (time - setOff.current.at) / moveMs));
      ctx.drawImage(room, 0, 0);
      drawScene(ctx, layout, { poses: now.poses, cart: now.folder && { ...now.folder, part } }, frame);
    };
    if (still) {
      draw(performance.now(), 0);
      return;
    }

    let request = 0;
    let last = -Infinity;
    const tick = (time: number) => {
      if (time - last >= FRAME_MS) {
        last = time;
        draw(time, Math.floor(time / FRAME_MS));
      }
      request = requestAnimationFrame(tick);
    };
    // Most browsers do this by themselves, but not in every case.
    const onVisibility = () => {
      cancelAnimationFrame(request);
      if (!document.hidden) request = requestAnimationFrame(tick);
    };
    onVisibility();
    document.addEventListener('visibilitychange', onVisibility);
    return () => {
      cancelAnimationFrame(request);
      document.removeEventListener('visibilitychange', onVisibility);
    };
  }, [layout, still, state, moveMs]);

  return (
    <canvas
      ref={canvasRef}
      width={layout.w}
      height={layout.h}
      className={styles.canvas}
      aria-hidden="true"
    />
  );
}
