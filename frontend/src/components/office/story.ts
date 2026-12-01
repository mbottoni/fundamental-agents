/**
 * What is happening in the office, kept apart from how it is drawn.
 *
 * THIS IS A PROTOTYPE: the company, its figures and the progress are made up.
 * In the finished site, the steps come from the real analysis (#148).
 */
import type { PersonId, Pose } from './characters';

export const COMPANY = { ticker: 'DEMO', name: 'Pixel Pine Tea' };

export type StepId = Exclude<PersonId, 'front'>;

export interface Step {
  id: StepId;
  person: string;
  doing: string;
  done: string;
  /** Only asking the SEC takes long enough to watch. The rest are replayed. */
  replay: boolean;
  ms: number;
}

/** In the order in which the real analysis does them. */
export const STEPS: Step[] = [
  { id: 'records', person: 'Records clerk', doing: 'Getting the filings from the SEC', done: 'Got the filings', replay: false, ms: 3200 },
  { id: 'business', person: 'Business analyst', doing: 'Rating the business', done: 'Rated the business', replay: true, ms: 2400 },
  { id: 'value', person: 'Valuation analyst', doing: 'Estimating its value', done: 'Estimated its value', replay: true, ms: 2400 },
  { id: 'numbers', person: 'Numbers analyst', doing: 'Working out the figures and past years', done: 'Worked out the figures', replay: true, ms: 2400 },
  { id: 'writer', person: 'Writer', doing: 'Putting the report together', done: 'Put the report together', replay: true, ms: 2400 },
];

export const ASKING_MS = 1200;
export const MOVING_MS = 1100;

/** The cases to try in the prototype. */
export const CASES = ['normal', 'onFile', 'failure'] as const;
export type Case = (typeof CASES)[number];
export const CASE_NAMES: Record<Case, string> = {
  normal: 'A new report',
  onFile: 'A report already on file',
  failure: 'The SEC does not answer',
};

export type Story =
  | { at: 'ready' }
  | { at: 'asking'; which: Case }
  /** The folder is on its way to this step. */
  | { at: 'moving'; which: Case; step: number }
  | { at: 'working'; which: Case; step: number }
  | { at: 'finished' }
  | { at: 'onFile' }
  | { at: 'failed'; step: number };

/** What comes next, and how long until then. Null when nothing does. */
export function next(story: Story): { story: Story; after: number } | null {
  if (story.at === 'asking') {
    return {
      story: story.which === 'onFile' ? { at: 'onFile' } : { at: 'moving', which: story.which, step: 0 },
      after: ASKING_MS,
    };
  }
  if (story.at === 'moving') return { story: { ...story, at: 'working' }, after: MOVING_MS };
  if (story.at === 'working') {
    const after = STEPS[story.step].ms;
    if (story.which === 'failure') return { story: { at: 'failed', step: story.step }, after };
    if (story.step === STEPS.length - 1) return { story: { at: 'finished' }, after };
    return { story: { at: 'moving', which: story.which, step: story.step + 1 }, after };
  }
  return null;
}

export const isRunning = (story: Story) => next(story) !== null;

/** Only a report that exists can be opened. */
export const hasReport = (story: Story) => story.at === 'finished' || story.at === 'onFile';

/** "Skip" hides only a replay, and never a real wait. */
export function canSkip(story: Story): boolean {
  if (story.at !== 'moving' && story.at !== 'working') return false;
  return story.which === 'normal' && story.step > 0;
}

export type StepState = 'waiting' | 'working' | 'done' | 'problem' | 'notStarted' | 'notNeeded';

export function stepState(story: Story, index: number): StepState {
  switch (story.at) {
    case 'finished':
      return 'done';
    case 'onFile':
      return 'notNeeded';
    case 'failed':
      return index < story.step ? 'done' : index === story.step ? 'problem' : 'notStarted';
    case 'moving':
      return index < story.step ? 'done' : 'waiting';
    case 'working':
      return index < story.step ? 'done' : index === story.step ? 'working' : 'waiting';
    default:
      return 'waiting';
  }
}

/** A person works only while their own step does. */
export function poses(story: Story): Record<PersonId, Pose> {
  const pose = (index: number): Pose => {
    const state = stepState(story, index);
    return state === 'working' || state === 'done' || state === 'problem' ? state : 'idle';
  };
  return {
    front: story.at === 'asking' ? 'working' : story.at === 'onFile' ? 'done' : 'idle',
    records: pose(0),
    business: pose(1),
    value: pose(2),
    numbers: pose(3),
    writer: pose(4),
  };
}

/** Where the folder is, or where it is going. */
export function folder(story: Story): { from: PersonId; to: PersonId } | null {
  if (story.at === 'moving') {
    return { from: story.step === 0 ? 'front' : STEPS[story.step - 1].id, to: STEPS[story.step].id };
  }
  if (story.at === 'working' || story.at === 'failed') {
    return { from: STEPS[story.step].id, to: STEPS[story.step].id };
  }
  if (story.at === 'finished') return { from: 'writer', to: 'writer' };
  if (story.at === 'onFile') return { from: 'front', to: 'front' };
  return null;
}

/** One sentence, which is also read out by screen readers when it changes. */
export function sentence(story: Story): string {
  switch (story.at) {
    case 'ready':
      return 'The office is ready. Which company should we look at?';
    case 'asking':
      return `The receptionist is taking your request for ${COMPANY.name}.`;
    case 'moving':
      return `The folder is on its way to the ${STEPS[story.step].person.toLowerCase()}.`;
    case 'working': {
      const step = STEPS[story.step];
      return `${step.person}: ${step.doing.charAt(0).toLowerCase()}${step.doing.slice(1)}.`;
    }
    case 'finished':
      return 'Your report is ready.';
    case 'onFile':
      return 'We already have this report on file, so nobody had to make it again.';
    case 'failed':
      return 'The SEC did not answer, so there is no report. Please try again later.';
  }
}

export const isReplay = (story: Story) =>
  (story.at === 'moving' || story.at === 'working') && STEPS[story.step].replay;
