'use client';

import React, { useEffect, useRef, useState } from 'react';
import type { PersonId, Pose } from './characters';
import { buttonFor, LAYOUTS, type Layout, type PlaceId } from './layout';
import { PALETTES, type Mood } from './palette';
import { drawRoom, drawScene } from './scene';
import { MOVING_MS } from './story';
import styles from './office.module.css';

/** Old games drew few pictures a second, and this is also kind to batteries. */
const FRAME_MS = 125;

export interface Place {
  id: PlaceId;
  label: string;
  /** The whole name, for screen readers. It has to begin with the label. */
  name: string;
}

interface Props {
  mood: Mood;
  still: boolean;
  poses: Record<PersonId, Pose>;
  folder: { from: PersonId; to: PersonId } | null;
  places: Place[];
  onOpen: (id: PlaceId) => void;
}

export default function OfficeScene({ mood, still, poses, folder, places, onOpen }: Props) {
  const frameRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [layout, setLayout] = useState<Layout>(LAYOUTS.wide);
  const [width, setWidth] = useState<number | null>(null);

  // A whole number of the screen's own pixels for each of ours, so that they
  // all have the same size and none is blurred.
  useEffect(() => {
    const frame = frameRef.current;
    if (!frame) return;
    const measure = () => {
      const space = frame.clientWidth;
      const chosen = space < 640 ? LAYOUTS.phone : LAYOUTS.wide;
      const density = window.devicePixelRatio || 1;
      const scale = Math.max(1, Math.floor((Math.min(space, 1536) * density) / chosen.w));
      setLayout(chosen);
      setWidth((chosen.w * scale) / density);
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(frame);
    return () => observer.disconnect();
  }, []);

  // When the folder last set off. Not state: it must not draw the page again.
  const folderKey = folder ? `${folder.from}-${folder.to}` : '';
  const setOff = useRef({ key: '', at: 0 });

  useEffect(() => {
    const canvas = canvasRef.current;
    const ctx = canvas?.getContext('2d');
    if (!canvas || !ctx) return;
    const palette = PALETTES[mood];
    ctx.imageSmoothingEnabled = false;

    const room = document.createElement('canvas');
    room.width = layout.w;
    room.height = layout.h;
    const roomCtx = room.getContext('2d');
    if (!roomCtx) return;
    drawRoom(roomCtx, layout, palette);

    if (setOff.current.key !== folderKey) setOff.current = { key: folderKey, at: performance.now() };
    const draw = (now: number, frame: number) => {
      const part = still ? 1 : Math.min(1, (now - setOff.current.at) / MOVING_MS);
      ctx.drawImage(room, 0, 0);
      drawScene(ctx, layout, palette, { poses, cart: folder && { ...folder, part } }, frame);
    };

    if (still) {
      draw(performance.now(), 0);
      return;
    }
    let request = 0;
    let last = -Infinity;
    const tick = (now: number) => {
      // The browser asks for no frames while the tab is hidden.
      if (now - last >= FRAME_MS) {
        last = now;
        draw(now, Math.floor(now / FRAME_MS));
      }
      request = requestAnimationFrame(tick);
    };
    request = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(request);
    // `folder` is a new object each time, and `folderKey` says when it changed.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [layout, mood, still, poses, folderKey]);

  const percent = (part: number, whole: number) => `${(part / whole) * 100}%`;

  return (
    <div ref={frameRef} className={styles.frame}>
      <div
        className={styles.scene}
        style={{ width: width ?? '100%', aspectRatio: `${layout.w} / ${layout.h}` }}
        data-layout={layout.name}
      >
        <canvas
          ref={canvasRef}
          width={layout.w}
          height={layout.h}
          className={styles.canvas}
          aria-hidden="true"
        />
        {places.map((place) => {
          const box = buttonFor(layout, place.id);
          return (
            <button
              key={place.id}
              type="button"
              aria-label={place.name}
              className={styles.place}
              data-place={place.id}
              onClick={() => onOpen(place.id)}
              style={{
                left: percent(box.x, layout.w),
                top: percent(box.y, layout.h),
                width: percent(box.w, layout.w),
                height: percent(box.h, layout.h),
              }}
            >
              <span className={styles.label}>{place.label}</span>
            </button>
          );
        })}
      </div>
    </div>
  );
}
