'use client';

import React, { useEffect, useMemo, useState } from 'react';
import { useReducedMotion } from '@/hooks/useReducedMotion';
import type { PlaceId } from './layout';
import MadeUpReport from './MadeUpReport';
import OfficeScene, { type Place } from './OfficeScene';
import OfficeWindow from './OfficeWindow';
import { MOOD_NAMES, MOODS, type Mood } from './palette';
import PixelText from './PixelText';
import {
  canSkip, CASE_NAMES, CASES, COMPANY, folder, hasReport, isReplay, isRunning, next, poses,
  sentence, STEPS, stepState, type Case, type Step, type StepState, type Story,
} from './story';
import styles from './office.module.css';

const STATE_NAMES: Record<StepState, string> = {
  waiting: 'Waiting',
  working: 'Working',
  done: 'Done',
  problem: 'Problem',
  notStarted: 'Not started',
  notNeeded: 'Not needed',
};

/** What each place is for. The people's real work is in #148. */
const PLACES: { id: PlaceId; label: string; title: string; text: string[] }[] = [
  {
    id: 'front', label: 'Front desk', title: 'Front desk',
    text: ['The receptionist takes your request, and tells you if there is a problem with the ticker or your daily limit.'],
  },
  {
    id: 'records', label: 'Records', title: 'Records clerk',
    text: ['Gets the company’s annual reports from the SEC.', 'This is usually the only step that takes long enough to watch.'],
  },
  {
    id: 'business', label: 'Business', title: 'Business analyst',
    text: ['Rates the business as strong, average or weak, from its filings.', 'It does not say whether to buy, hold or sell.'],
  },
  {
    id: 'value', label: 'Value', title: 'Valuation analyst',
    text: ['Estimates what the company is worth, for discount rates from 8% to 10%.', 'If its figures do not allow an estimate, the report says why.'],
  },
  {
    id: 'numbers', label: 'Numbers', title: 'Numbers analyst',
    text: ['Works out the past years, and measures such as margins and growth.', 'A figure that cannot be found is left out. It is never shown as zero.'],
  },
  {
    id: 'writer', label: 'Writer', title: 'Writer',
    text: ['Puts everything together into your report, with its source and its limits.'],
  },
  {
    id: 'mine', label: 'Your desk', title: 'Your desk',
    text: [
      'Your ratings, the prices you enter, your calls and your portfolio will be here.',
      'Only you can see them. They are never in a report that is shared.',
    ],
  },
  { id: 'cabinet', label: 'Files', title: 'Filing cabinet', text: ['Your past reports will be here. Older ones will still open.'] },
  {
    id: 'board', label: 'Alerts', title: 'Message board',
    text: ['Your saved alerts will be here.', 'New reports do not make alerts yet, so it will not promise any.'],
  },
  {
    id: 'account', label: 'Account', title: 'Account office',
    text: ['Your plan, password, data and account settings will be here.', 'Payments and deleting your account will stay plain and clear.'],
  },
];

export default function OfficePrototype() {
  const deviceReduces = useReducedMotion();
  // The server cannot know the setting, and the first version of the page has
  // to be the same as the server's.
  const [loaded, setLoaded] = useState(false);
  useEffect(() => setLoaded(true), []);
  const reducedMotion = loaded && deviceReduces;
  const [story, setStory] = useState<Story>({ at: 'ready' });
  const [mood, setMood] = useState<Mood>('cosy');
  const [which, setWhich] = useState<Case>('normal');
  const [wantsStill, setWantsStill] = useState(false);
  const [ticker, setTicker] = useState('');
  const [problem, setProblem] = useState('');
  const [open, setOpen] = useState<PlaceId | 'report' | null>(null);
  const still = reducedMotion || wantsStill;

  useEffect(() => {
    const coming = next(story);
    if (!coming) return;
    const timer = setTimeout(() => setStory(coming.story), coming.after);
    return () => clearTimeout(timer);
  }, [story]);

  const ask = (e: React.FormEvent) => {
    e.preventDefault();
    if (ticker.trim().toUpperCase() !== COMPANY.ticker) {
      setProblem(`This prototype has only one company, and it is made up. Enter ${COMPANY.ticker}.`);
      return;
    }
    setProblem('');
    setStory({ at: 'asking', which });
  };

  const people = useMemo(() => poses(story), [story]);
  const stateOf = (id: PlaceId): StepState | null => {
    const index = STEPS.findIndex((step) => step.id === id);
    return index < 0 || story.at === 'ready' ? null : stepState(story, index);
  };
  const places: Place[] = PLACES.map(({ id, label, title }) => {
    const state = stateOf(id);
    const name = title.startsWith(label) ? title : `${label}: ${title}`;
    return { id, label, name: state ? `${name}, ${STATE_NAMES[state].toLowerCase()}` : name };
  });

  const shown = PLACES.find((place) => place.id === open);
  const shownState = shown && stateOf(shown.id);
  const running = isRunning(story);

  return (
    <div className={`${styles.page} ${styles[mood]}`} data-still={still}>
      <p className={styles.banner}>
        <strong>Prototype.</strong> The company, its figures and its progress are all made up.
      </p>

      <header className={styles.header}>
        <h1>
          <PixelText text="The Office" size={4} />
        </h1>
        <nav aria-label="Menu">
          <details className={styles.menu}>
            <summary>Menu</summary>
            <ul>
              {PLACES.map((place) => (
                <li key={place.id}>
                  <button
                    type="button"
                    onClick={(e) => {
                      // So that the keyboard comes back to the menu, because this
                      // button is hidden once the menu closes.
                      const menu = e.currentTarget.closest('details');
                      menu?.querySelector('summary')?.focus();
                      menu?.removeAttribute('open');
                      setOpen(place.id);
                    }}
                  >
                    {place.title}
                  </button>
                </li>
              ))}
            </ul>
          </details>
        </nav>
      </header>

      <main className={styles.main}>
        <div className={styles.controls}>
        <form className={styles.ask} onSubmit={ask}>
          <label htmlFor="ticker">Which company?</label>
          <div className={styles.askRow}>
            <input
              id="ticker"
              value={ticker}
              onChange={(e) => setTicker(e.target.value)}
              placeholder={`Enter ${COMPANY.ticker}`}
              maxLength={10}
              autoComplete="off"
              autoCapitalize="characters"
              spellCheck={false}
              aria-describedby={problem ? 'ticker-problem' : undefined}
              aria-invalid={problem ? true : undefined}
            />
            <button type="submit" className={styles.primary} disabled={running}>
              {running ? 'Working…' : 'Start'}
            </button>
          </div>
          {problem && (
            <p id="ticker-problem" role="alert" className={styles.problem}>
              {problem}
            </p>
          )}
        </form>

        <div className={styles.status}>
          <p role="status" className={styles.sentence}>
            {sentence(story)}
          </p>
          {isReplay(story) && <p className={styles.replay}>Replay: slowed down so you can see it</p>}
          {canSkip(story) && (
            <button
              type="button"
              className={styles.secondary}
              onClick={() => {
                setStory({ at: 'finished' });
                setOpen('report');
              }}
            >
              Skip to the report
            </button>
          )}
          {hasReport(story) && (
            <button type="button" className={styles.primary} onClick={() => setOpen('report')}>
              Open the report
            </button>
          )}
        </div>
        </div>

        <OfficeScene
          mood={mood}
          still={still}
          poses={people}
          folder={folder(story)}
          places={places}
          onOpen={setOpen}
        />

        <div className={styles.below}>
          <section className={styles.panel} aria-labelledby="progress">
            <h2 id="progress">
              <PixelText text="Progress" size={2} />
            </h2>
            <ol className={styles.steps}>
              {STEPS.map((step: Step, index) => {
                const state = stepState(story, index);
                return (
                  <li key={step.id} data-state={state}>
                    <span>
                      <strong>{step.person}</strong>
                      <br />
                      {state === 'done' ? step.done : step.doing}
                    </span>
                    <span className={styles.stepState}>{STATE_NAMES[state]}</span>
                  </li>
                );
              })}
            </ol>
          </section>

          <section className={styles.panel} aria-labelledby="try">
            <h2 id="try">
              <PixelText text="Try it" size={2} />
            </h2>
            <p>These choices are only for the prototype.</p>
            <fieldset>
              <legend>Mood</legend>
              <div className={styles.choices}>
                {MOODS.map((name) => (
                  <label key={name}>
                    <input type="radio" name="mood" checked={mood === name} onChange={() => setMood(name)} />
                    {MOOD_NAMES[name]}
                  </label>
                ))}
              </div>
            </fieldset>
            <fieldset disabled={running}>
              <legend>What happens next time</legend>
              <div className={styles.choices}>
                {CASES.map((name) => (
                  <label key={name}>
                    <input type="radio" name="case" checked={which === name} onChange={() => setWhich(name)} />
                    {CASE_NAMES[name]}
                  </label>
                ))}
              </div>
            </fieldset>
            <label className={styles.check}>
              <input
                type="checkbox"
                checked={still}
                disabled={reducedMotion}
                onChange={(e) => setWantsStill(e.target.checked)}
              />
              Still pictures{reducedMotion && ' (your device asks for less motion)'}
            </label>
          </section>
        </div>
      </main>

      {open === 'report' && (
        <OfficeWindow title="Report" wide onClose={() => setOpen(null)}>
          <MadeUpReport />
        </OfficeWindow>
      )}
      {shown && (
        <OfficeWindow key={shown.id} title={shown.title} onClose={() => setOpen(null)}>
          {shown.text.map((text) => (
            <p key={text}>{text}</p>
          ))}
          {shownState && (
            <p>
              <strong>Now:</strong> {STATE_NAMES[shownState]}
            </p>
          )}
        </OfficeWindow>
      )}
    </div>
  );
}
