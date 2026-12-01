'use client';

import React, { useMemo, useState } from 'react';
import PixelText from '../art/PixelText';
import { Button, Kit, Menu, Panel, Window } from '../kit';
import { EXAMPLE_NAMES, EXAMPLES, type ExampleName } from './examples';
import OfficeScene, { PLACE_IDS, placeName, type OfficeSceneProps } from './OfficeScene';
import type { PlaceId } from './layout';

/** The office in fixed, made-up states, for checking. Nobody here is working. */
export default function SceneSheet() {
  const [name, setName] = useState<ExampleName>('Quiet');
  const [still, setStill] = useState(false);
  const [open, setOpen] = useState<PlaceId | null>(null);
  const { poses, folder } = EXAMPLES[name];

  const places = useMemo(
    () =>
      ({
        ...Object.fromEntries(PLACE_IDS.map((id) => [id, () => setOpen(id)])),
        // One that is a link, because a place can be either.
        account: '/office/kit',
      }) as OfficeSceneProps['places'],
    []
  );

  return (
    <Kit>
      <main className="mx-auto max-w-[1584px] px-4 py-6">
        <div className="mx-auto mb-6 flex max-w-6xl flex-wrap items-center justify-between gap-4">
          <h1>
            <PixelText text="Scene" size={4} />
          </h1>
          <Menu
            label="Menu"
            align="right"
            current="/office/scene"
            links={[
              { href: '/office/scene', label: 'Office scene' },
              { href: '/office/kit', label: 'Office kit' },
              { href: '/office/art', label: 'Office art' },
            ]}
          />
        </div>
        <p className="mx-auto mb-6 max-w-6xl">
          The office in fixed, made-up states. This page is only for checking it. Nobody here is
          doing any real work.
        </p>
        <OfficeScene poses={poses} folder={folder} places={places} still={still} moveMs={1200} />
        <Panel className="mx-auto mt-8 max-w-6xl">
          <fieldset>
            <legend className="mb-2 font-bold">What the office shows</legend>
            <div className="flex flex-wrap gap-x-6">
              {EXAMPLE_NAMES.map((one) => (
                <label key={one} className="flex min-h-[44px] items-center gap-2">
                  <input
                    type="radio"
                    name="example"
                    checked={one === name}
                    onChange={() => setName(one)}
                  />
                  {one}
                </label>
              ))}
            </div>
          </fieldset>
          <label className="mt-2 flex min-h-[44px] w-fit items-center gap-2">
            <input type="checkbox" checked={still} onChange={(e) => setStill(e.target.checked)} />
            Still pictures
          </label>
          <p role="status">Now showing: {name}</p>
        </Panel>
      </main>
      {open && (
        <Window title="Example" onClose={() => setOpen(null)}>
          <p className="mb-5">You opened this place: {placeName(open, poses)}</p>
          <Button onClick={() => setOpen(null)}>Go back</Button>
        </Window>
      )}
    </Kit>
  );
}
