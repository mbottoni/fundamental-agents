'use client';

import dynamic from 'next/dynamic';
import Link from 'next/link';
import React, { useEffect, useRef, useState } from 'react';
import { useReducedMotion } from '@/hooks/useReducedMotion';
import { PEOPLE, POSE_NAMES, type PersonId, type Pose } from '../art/people';
import { buttonFor, LAYOUTS, type Layout, type PlaceId } from './layout';
import type { PictureProps } from './Picture';
import styles from './scene.module.css';

/** Below this, the office is taller than it is wide. */
const PHONE_BELOW = 640;
const WIDEST = 1536;

// A deploy replaces this file. Without the catch, a page that is already open
// would fail as a whole.
const Picture = dynamic<PictureProps>(
  () => import('./Picture').catch(() => ({ default: PictureUnavailable })),
  { ssr: false }
);

function PictureUnavailable() {
  return (
    <p className={styles.unavailable} role="status">
      The picture could not be loaded. Everything here still works.
    </p>
  );
}

/** Each place's label. In this order, which is also the keyboard's. */
const LABELS: Record<PlaceId, string> = {
  front: 'Front desk',
  records: 'Records',
  business: 'Business',
  value: 'Value',
  numbers: 'Numbers',
  writer: 'Writer',
  mine: 'Your desk',
  cabinet: 'Files',
  board: 'Alerts',
  account: 'Account',
};
export const PLACE_IDS = Object.keys(LABELS) as PlaceId[];

const isPerson = (id: PlaceId): id is PersonId => id in PEOPLE;

/** It begins with the label, so that people can say what they see. */
export function placeName(id: PlaceId, poses: Record<PersonId, Pose>): string {
  if (!isPerson(id)) return LABELS[id];
  return `${LABELS[id]}: ${PEOPLE[id]}. ${POSE_NAMES[poses[id]]}`;
}

export interface OfficeSceneProps extends Omit<PictureProps, 'layout' | 'still'> {
  /** Still pictures. They are always still if the device asks for less motion. */
  still?: boolean;
  /** Where each place goes: an address, or what to do. */
  places: Record<PlaceId, string | (() => void)>;
}

/**
 * The office, drawn from the state that the page gives it. It loads no data,
 * decides nothing and never makes up progress. Every place is a real link or
 * button, and works without the picture. The page has to say what is happening
 * in text too, because the picture is hidden from screen readers.
 */
export default function OfficeScene({
  still = false,
  places,
  poses,
  folder,
  moveMs,
}: OfficeSceneProps) {
  const reducedMotion = useReducedMotion();
  const frame = useRef<HTMLDivElement>(null);
  // Not known on the server. Until then the places are a plain list, with no
  // inline styles in the page's HTML, which a strict policy would block (#42).
  const [fit, setFit] = useState<{ layout: Layout; width: number } | null>(null);

  useEffect(() => {
    const element = frame.current;
    if (!element) return;
    // A whole number of the screen's own pixels for each of ours, so that they
    // all have the same size and none is blurred.
    const measure = () => {
      const space = element.clientWidth;
      const layout = space < PHONE_BELOW ? LAYOUTS.phone : LAYOUTS.wide;
      const density = window.devicePixelRatio || 1;
      const scale = Math.max(1, Math.floor((Math.min(space, WIDEST) * density) / layout.w));
      const width = (layout.w * scale) / density;
      setFit((now) => (now?.layout === layout && now.width === width ? now : { layout, width }));
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    // The density can change and leave the size the same, such as when the
    // window moves to another screen.
    window.addEventListener('resize', measure);
    return () => {
      observer.disconnect();
      window.removeEventListener('resize', measure);
    };
  }, []);

  const percent = (part: number, whole: number) => `${(part / whole) * 100}%`;
  const position = (id: PlaceId) => {
    if (!fit) return undefined;
    const { layout } = fit;
    const box = buttonFor(layout, id);
    return {
      left: percent(box.x, layout.w),
      top: percent(box.y, layout.h),
      width: percent(box.w, layout.w),
      height: percent(box.h, layout.h),
    };
  };

  return (
    <div ref={frame} className={styles.frame}>
      <div
        className={styles.scene}
        data-layout={fit?.layout.name}
        style={
          fit
            ? { width: fit.width, height: (fit.width * fit.layout.h) / fit.layout.w }
            : undefined
        }
      >
        {fit && (
          <Picture
            layout={fit.layout}
            still={still || reducedMotion}
            poses={poses}
            folder={folder}
            moveMs={moveMs}
          />
        )}
        {PLACE_IDS.map((id) => {
          const to = places[id];
          const shared = {
            className: styles.place,
            style: position(id),
            'aria-label': placeName(id, poses),
            'data-place': id,
          };
          const label = <span className={styles.label}>{LABELS[id]}</span>;
          return typeof to === 'string' ? (
            <Link key={id} href={to} {...shared}>
              {label}
            </Link>
          ) : (
            <button key={id} type="button" onClick={to} {...shared}>
              {label}
            </button>
          );
        })}
      </div>
    </div>
  );
}
