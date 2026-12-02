/**
 * What the office shows for a real analysis. Only what the server says has
 * happened, so nothing here is made up. Steps that ended before the page heard
 * of them are replayed one by one, and are labelled as replays.
 */
import { PEOPLE, PERSON_IDS, type PersonId, type Pose } from '../art/people';
import type { AnalysisJob, AnalysisJobProgress, AnalysisStep } from '@/types';

export type Step = AnalysisStep['name'];
export const STEPS: Step[] = ['filings', 'business', 'value', 'figures', 'report'];

/** Who does each step. */
export const PERSON: Record<Step, PersonId> = {
  filings: 'records',
  business: 'business',
  value: 'value',
  figures: 'numbers',
  report: 'writer',
};

export const WORK: Record<Step, string> = {
  filings: 'Getting the filings from the SEC',
  business: 'Rating the business',
  value: 'Estimating its value',
  figures: 'Working out the figures and past years',
  report: 'Putting the report together',
};

/** How long each replayed step is shown. */
export const REPLAY_MS = 1600;

export type StepState = 'waiting' | 'working' | 'done' | 'problem' | 'notNeeded';

export interface View {
  poses: Record<PersonId, Pose>;
  folder: { from: PersonId; to: PersonId } | null;
  sentence: string;
  /** Showing a step again that has already ended. */
  replaying: boolean;
  states: Record<Step, StepState>;
  /** The report can be opened. */
  ready: boolean;
}

type Job = AnalysisJob | AnalysisJobProgress;

const stepsOf = (job: Job): AnalysisStep[] => ('steps' in job ? job.steps : []);

/** How many steps have ended well, from the first. */
export const doneCount = (job: Job | null) => {
  const steps = job ? stepsOf(job) : [];
  const first = steps.findIndex((step) => step.state !== 'done');
  return first === -1 ? steps.length : first;
};

/**
 * `shown` is how many of the steps that ended have been shown so far. `onFile`
 * means that the server had the report already, so nobody did any work.
 */
export function view(job: Job | null, shown: number, onFile: boolean): View {
  const poses = Object.fromEntries(PERSON_IDS.map((id) => [id, 'idle'])) as View['poses'];
  const states = Object.fromEntries(STEPS.map((step) => [step, 'waiting'])) as View['states'];
  const at = (to: PersonId, from: PersonId = to) => ({ from, to });
  const result = (sentence: string, folder: View['folder'], extra: Partial<View> = {}): View => ({
    poses, states, sentence, folder, replaying: false, ready: false, ...extra,
  });

  if (!job) return result('The office is ready. Which company should we look at?', null);
  if (onFile) {
    STEPS.forEach((step) => (states[step] = 'notNeeded'));
    return result(
      `We already had a report on ${job.ticker}, from the filing cabinet. Nobody had to work on it.`,
      at('front'),
      { ready: job.status === 'complete' }
    );
  }

  const steps = stepsOf(job);
  const done = doneCount(job);
  const upTo = Math.min(shown, done);
  steps.slice(0, upTo).forEach((step) => {
    states[step.name] = 'done';
    poses[PERSON[step.name]] = 'done';
  });
  const previous = upTo > 0 ? PERSON[steps[upTo - 1].name] : 'front';
  const next = steps[upTo];

  if (next && (upTo < done || next.state === 'working')) {
    const person = PERSON[next.name];
    states[next.name] = 'working';
    poses[person] = 'working';
    return result(`${PEOPLE[person]}: ${WORK[next.name]}.`, at(person, previous), {
      replaying: upTo < done,
    });
  }
  if (next?.state === 'failed' || job.status === 'failed') {
    const person = next ? PERSON[next.name] : 'front';
    if (next) states[next.name] = 'problem';
    poses[person] = 'problem';
    return result(job.error_message || 'The analysis stopped.', at(person, previous));
  }
  if (job.status === 'complete') {
    // Everyone who worked on it is pleased.
    return result('Your report is ready.', at(previous), { ready: true });
  }
  if (job.status === 'pending') {
    const again = 'attempts' in job && job.attempts > 0;
    return result(
      again ? 'Something went wrong, so it is waiting to be tried again.' : 'Waiting for a free worker.',
      at('front')
    );
  }
  // Started, with no step yet, or from a server that has none.
  return result('The analysis has started.', at(previous));
}
