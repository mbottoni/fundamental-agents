/**
 * The home page's demo (#156): a made-up company, labelled as one. Nothing here
 * is real work, so it must never be used for a real analysis, which `story.ts`
 * shows from the server's steps.
 */
import { PEOPLE, PERSON_IDS, type PersonId, type Pose } from '../art/people';
import { PERSON, STEPS, WORK, type StepState } from './story';

export const DEMO_COMPANY = 'Example Co.';

/** The request at the front desk, each step, then the finished report. */
export const DEMO_LENGTH = STEPS.length + 2;

export interface DemoView {
  poses: Record<PersonId, Pose>;
  folder: { from: PersonId; to: PersonId };
  sentence: string;
  states: Record<(typeof STEPS)[number], StepState>;
}

export function demoView(at: number): DemoView {
  const poses = Object.fromEntries(PERSON_IDS.map((id) => [id, 'idle'])) as DemoView['poses'];
  const states = Object.fromEntries(STEPS.map((step) => [step, 'waiting'])) as DemoView['states'];
  if (at <= 0) {
    poses.front = 'working';
    return {
      poses,
      states,
      folder: { from: 'front', to: 'front' },
      sentence: `${PEOPLE.front}: Taking the request for ${DEMO_COMPANY}`,
    };
  }
  const upTo = Math.min(at - 1, STEPS.length);
  STEPS.slice(0, upTo).forEach((step) => {
    states[step] = 'done';
    poses[PERSON[step]] = 'done';
  });
  const previous = upTo > 0 ? PERSON[STEPS[upTo - 1]] : 'front';
  if (upTo === STEPS.length) {
    return {
      poses,
      states,
      folder: { from: previous, to: previous },
      sentence: `The report on ${DEMO_COMPANY} is ready.`,
    };
  }
  const step = STEPS[upTo];
  const person = PERSON[step];
  states[step] = 'working';
  poses[person] = 'working';
  return {
    poses,
    states,
    folder: { from: previous, to: person },
    sentence: `${PEOPLE[person]}: ${WORK[step]}.`,
  };
}
