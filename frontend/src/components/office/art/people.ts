/** Who works in the office. With no art, so that a page can use it on its own. */
export const PEOPLE = {
  front: 'Receptionist',
  records: 'Records clerk',
  business: 'Business analyst',
  value: 'Valuation analyst',
  numbers: 'Numbers analyst',
  writer: 'Writer',
} as const;
export type PersonId = keyof typeof PEOPLE;
export const PERSON_IDS = Object.keys(PEOPLE) as PersonId[];

export const POSES = ['idle', 'working', 'done', 'problem'] as const;
export type Pose = (typeof POSES)[number];

export const POSE_NAMES: Record<Pose, string> = {
  idle: 'Idle',
  working: 'Working',
  done: 'Finished',
  problem: 'Has a problem',
};
