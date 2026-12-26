'use client';

import React, { useState } from 'react';
import PixelText from '../art/PixelText';
import { Button, ButtonLink, Field, Kit, Menu, Message, Panel, PanelState, Table, Tabs, Window } from '.';

function Part({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <Panel className="mt-8">
      <h2 className="mb-4 text-lg font-bold">{title}</h2>
      {children}
    </Panel>
  );
}

const none = () => {};

/** Every part of the kit in every state, for checking. All of it is made up. */
export default function KitSheet() {
  const [tab, setTab] = useState('one');
  const [open, setOpen] = useState<'short' | 'long' | null>(null);
  const [tries, setTries] = useState(0);

  return (
    <Kit>
      <main className="mx-auto max-w-4xl px-5 py-8">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <h1>
            <PixelText text="Office kit" size={4} />
          </h1>
          <Menu
            label="Menu"
            align="right"
            current="/office/kit"
            links={[
              { href: '/office/scene', label: 'Office scene' },
              { href: '/office/kit', label: 'Office kit' },
              { href: '/office/art', label: 'Office art' },
            ]}
          />
        </div>
        <p className="mt-4">
          Every part of the office’s interface. This page is only for checking them, and
          everything on it is made up.
        </p>

        <Part title="Buttons">
          <div className="flex flex-wrap gap-5">
            <Button kind="primary">Primary</Button>
            <Button>Secondary</Button>
            <Button kind="danger">Danger</Button>
            <ButtonLink href="/office/kit">A link</ButtonLink>
            <Button kind="primary" disabled>
              Turned off
            </Button>
          </div>
        </Part>

        <Part title="Fields">
          <div className="grid gap-5 sm:grid-cols-2">
            <Field label="Simple" placeholder="Example" />
            <Field label="With a hint" hint="This says more about it." />
            <Field
              label="With a problem"
              hint="Up to six letters."
              error="Please enter a ticker."
              defaultValue="??"
            />
            <Field label="Turned off" disabled defaultValue="Cannot be changed" />
          </div>
        </Part>

        <Part title="Messages">
          <div className="grid gap-4">
            <Message>This is for information.</Message>
            <Message kind="good">Something worked.</Message>
            <Message kind="warning">Something needs care.</Message>
            <Message kind="bad">Something went wrong.</Message>
          </div>
        </Part>

        <Part title="Loading, nothing, a problem and ready">
          <PanelState loading>{null}</PanelState>
          <PanelState loading={false} isEmpty emptyMessage="There are no reports yet.">
            {null}
          </PanelState>
          <PanelState
            loading={false}
            error="This could not be loaded."
            onRetry={() => setTries((n) => n + 1)}
          >
            {null}
          </PanelState>
          <PanelState loading={false}>
            <p>Ready. Tried again: {tries}</p>
          </PanelState>
        </Part>

        <Part title="Table">
          <Table
            caption="Made-up figures, in millions of dollars"
            columns={[
              { label: 'Year ended' },
              { label: 'Revenue', number: true },
              { label: 'Net income', number: true },
              { label: 'Free cash flow', number: true },
            ]}
            rows={[
              { key: '2025', cells: ['2025-12-31', '1,204.5', '98.1', '110.0'] },
              { key: '2024', cells: ['2024-12-31', '987.0', '-12.4', 'Not available'] },
            ]}
          />
        </Part>

        <Part title="Tabs">
          <Tabs
            label="Example"
            selected={tab}
            onSelect={setTab}
            tabs={[
              { id: 'one', label: 'First', content: <p>The first part.</p> },
              { id: 'two', label: 'Second', content: <p>The second part.</p> },
              { id: 'three', label: 'Third', content: <p>The third part.</p> },
            ]}
          />
        </Part>

        <Part title="Windows">
          <div className="flex flex-wrap gap-5">
            <Button onClick={() => setOpen('short')}>Open a short window</Button>
            <Button onClick={() => setOpen('long')}>Open a long window</Button>
          </div>
        </Part>
      </main>

      {open === 'short' && (
        <Window title="Your desk" onClose={() => setOpen(null)}>
          <p className="mb-5">Only you can see what is at your desk.</p>
          <form onSubmit={(e) => e.preventDefault()}>
            <Field label="Made-up price" inputMode="decimal" onChange={none} />
            <Button type="submit" kind="primary" className="mt-5">
              Save
            </Button>
          </form>
        </Window>
      )}
      {open === 'long' && (
        <Window title="Report" wide onClose={() => setOpen(null)}>
          {Array.from({ length: 30 }, (_, i) => (
            <p key={i} className="mb-4">
              Paragraph {i + 1}. Long text uses the normal font, so that it is easy to read.
            </p>
          ))}
          <p>The end.</p>
        </Window>
      )}
    </Kit>
  );
}
