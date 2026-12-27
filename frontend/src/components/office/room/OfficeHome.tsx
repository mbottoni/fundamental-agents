'use client';

import Link from 'next/link';
import React, { useEffect, useMemo, useState } from 'react';
import InterfaceSwitch from '@/components/InterfaceSwitch';
import { useReducedMotion } from '@/hooks/useReducedMotion';
import { HOME_FEATURES, HOME_LEAD } from '@/lib/homeText';
import { LEGAL_LINKS } from '@/lib/legalText';
import { PEOPLE } from '../art/people';
import PixelText from '../art/PixelText';
import { Button, ButtonLink, Kit, Message, Panel, Window } from '../kit';
import type { PlaceId } from '../scene/layout';
import OfficeScene from '../scene/OfficeScene';
import { DEMO_COMPANY, DEMO_LENGTH, demoView } from './demo';
import { PERSON, REPLAY_MS, STEPS, WORK, type StepState } from './story';

const STATE_WORDS: Partial<Record<StepState, string>> = {
  waiting: 'Waiting',
  working: 'Working',
  done: 'Done',
};

/** What each place is for, when someone opens it in the demo. */
const ABOUT: Record<PlaceId, { title: string; text: string }> = {
  front: {
    title: PEOPLE.front,
    text: 'Takes your request: the ticker of a company that files its annual reports with the SEC. Funds, ETFs and companies that do not file there cannot be analysed.',
  },
  records: {
    title: PEOPLE.records,
    text: `${WORK.filings}. Annual figures come from the SEC, and can be many months old.`,
  },
  business: {
    title: PEOPLE.business,
    text: `${WORK.business}: strong, average or weak, from profitability, growth and financial health. Some companies, such as banks, cannot be rated.`,
  },
  value: {
    title: PEOPLE.value,
    text: `${WORK.value}: a range from a discounted cash flow (DCF) at three rates, when there is enough data.`,
  },
  numbers: {
    title: PEOPLE.numbers,
    text: `${WORK.figures}: 15 key ratios and up to five years of results. A figure that was not found says "Not available". It is never shown as 0.`,
  },
  writer: {
    title: PEOPLE.writer,
    text: `${WORK.report}. It has no share price and no buy, hold or sell call, so both stay private to you.`,
  },
  mine: {
    title: 'Your desk',
    text: 'Enter a share price to get your own buy, hold or sell call, and keep a list of your holdings. Other users cannot see them.',
  },
  cabinet: { title: 'Files', text: 'Every report you have asked for.' },
  board: {
    title: 'Alerts',
    text: 'Alerts saved from older reports. New reports do not raise any.',
  },
  account: {
    title: 'Account',
    text: 'Your plan and password. You can download everything stored about you, or delete your account.',
  },
};

/** The home page in the office (#156). The demo is made up, and says so. */
export default function OfficeHome() {
  const reducedMotion = useReducedMotion();
  const [at, setAt] = useState(0);
  // Still with reduced motion, until someone asks it to play. The server does
  // not know the setting, so it starts once the page has loaded.
  const [loaded, setLoaded] = useState(false);
  useEffect(() => setLoaded(true), []);
  const [playing, setPlaying] = useState<boolean | null>(null);
  const moving = playing ?? (loaded && !reducedMotion);
  const [open, setOpen] = useState<PlaceId | null>(null);

  useEffect(() => {
    if (!moving || open) return;
    const timer = setTimeout(() => setAt((now) => (now + 1) % DEMO_LENGTH), REPLAY_MS);
    return () => clearTimeout(timer);
  }, [moving, open, at]);

  const now = demoView(at);
  const places = useMemo(
    () =>
      Object.fromEntries(
        (Object.keys(ABOUT) as PlaceId[]).map((id) => [id, () => setOpen(id)])
      ) as Record<PlaceId, () => void>,
    []
  );

  return (
    <Kit>
      <header className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-4 pt-6">
        <h1>
          <PixelText text="StockAnalyzer" size={4} />
        </h1>
        <nav aria-label="Site" className="flex flex-wrap items-center gap-x-5 gap-y-3">
          <Link href="/pricing" className="underline underline-offset-4">
            Pricing
          </Link>
          <Link href="/login" className="underline underline-offset-4">
            Log In
          </Link>
          <ButtonLink href="/register" kind="primary">
            Sign Up
          </ButtonLink>
        </nav>
      </header>

      <main className="mx-auto max-w-[1584px] px-4 pb-12 pt-8">
        <section className="mx-auto mb-10 max-w-6xl">
          <p className="mb-2 text-3xl font-bold text-[var(--title)]">
            Company reports from SEC filings
          </p>
          <p className="mb-6 max-w-3xl text-lg">{HOME_LEAD}</p>
          <div className="flex flex-wrap gap-5">
            <ButtonLink href="/register" kind="primary">
              Start now for free
            </ButtonLink>
            <ButtonLink href="/pricing">Pricing</ButtonLink>
          </div>
        </section>

        <section aria-labelledby="demo-title" className="mb-10">
          <div className="mx-auto mb-4 max-w-6xl">
            <h2 id="demo-title" className="mb-3 text-2xl font-bold">
              How a report is made
            </h2>
            <Message>
              A demo, with a made-up company called {DEMO_COMPANY} Nothing here is real work. In
              the office, people work only while a real step of your analysis runs.
            </Message>
            <div className="mt-4 flex min-h-[48px] flex-wrap items-center gap-x-5 gap-y-3">
              <p id="demo-now" className="min-w-0 flex-1 basis-64 text-lg font-semibold">
                {now.sentence}
              </p>
              <Button onClick={() => setPlaying(!moving)}>
                {moving ? 'Pause the demo' : 'Play the demo'}
              </Button>
            </div>
          </div>
          <OfficeScene
            still={!moving}
            poses={now.poses}
            folder={now.folder}
            places={places}
            moveMs={REPLAY_MS / 2}
          />
          <Panel className="mx-auto mt-6 max-w-6xl">
            <h3 className="mb-3 text-lg font-bold">The steps, in the demo</h3>
            <ol className="grid gap-1">
              {STEPS.map((step) => (
                <li key={step} className="flex justify-between gap-4 border-b-2 border-[#d8bd90] py-2">
                  <span>
                    <strong>{PEOPLE[PERSON[step]]}</strong>: {WORK[step]}
                  </span>
                  <span className="shrink-0 font-bold">{STATE_WORDS[now.states[step]]}</span>
                </li>
              ))}
            </ol>
          </Panel>
        </section>

        <section aria-labelledby="features-title" className="mx-auto mb-10 max-w-6xl">
          <h2 id="features-title" className="mb-4 text-2xl font-bold">
            What you get
          </h2>
          <ul className="grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
            {HOME_FEATURES.map(({ title, description }) => (
              <li key={title}>
                <Panel className="h-full">
                  <h3 className="mb-2 font-bold">{title}</h3>
                  <p>{description}</p>
                </Panel>
              </li>
            ))}
          </ul>
        </section>
      </main>

      <footer className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-4 pb-8">
        <p>Financial data provided for educational purposes only. Not investment advice.</p>
        <ul className="flex flex-wrap gap-x-6 gap-y-2">
          {LEGAL_LINKS.map((link) => (
            <li key={link.href}>
              <Link href={link.href} className="underline underline-offset-4">
                {link.label}
              </Link>
            </li>
          ))}
        </ul>
        <InterfaceSwitch to="classic" className="underline underline-offset-4" />
      </footer>

      {open && (
        <Window title={ABOUT[open].title} onClose={() => setOpen(null)}>
          <p>{ABOUT[open].text}</p>
        </Window>
      )}
    </Kit>
  );
}
