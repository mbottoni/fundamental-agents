/** Fixed, made-up states, for checking the scene. Nothing here is real work. */
import { PERSON_IDS, type PersonId, type Pose } from '../art/people';
import type { PictureProps } from './Picture';

type Example = Pick<PictureProps, 'poses' | 'folder'>;

const everyone = (pose: Pose) =>
  Object.fromEntries(PERSON_IDS.map((id) => [id, pose])) as Record<PersonId, Pose>;

const at = (id: PersonId) => ({ from: id, to: id });

export const EXAMPLES = {
  Quiet: { poses: everyone('idle'), folder: null },
  'Front desk working': { poses: { ...everyone('idle'), front: 'working' }, folder: at('front') },
  'Value working': {
    poses: { ...everyone('idle'), records: 'done', business: 'done', value: 'working' },
    folder: at('value'),
  },
  'Folder moving': {
    poses: { ...everyone('idle'), records: 'done', business: 'done' },
    folder: { from: 'business', to: 'value' },
  },
  Finished: { poses: { ...everyone('done'), front: 'idle' }, folder: at('writer') },
  'A problem': { poses: { ...everyone('idle'), records: 'problem' }, folder: at('records') },
} satisfies Record<string, Example>;

export type ExampleName = keyof typeof EXAMPLES;
export const EXAMPLE_NAMES = Object.keys(EXAMPLES) as ExampleName[];
