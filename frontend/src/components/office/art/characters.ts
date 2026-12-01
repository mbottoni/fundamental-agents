/**
 * The people in the office, as rows of letters: one letter is one pixel.
 *
 * Original art, made for this site. Each person has their own outline, so they
 * can be told apart without colour.
 *
 * K outline  S s skin  H h hair  E eye  M mouth  G glasses  W shine
 * C c clothes  A a their own colour  . nothing
 */
import { PALETTE } from './palette';
import type { Pixels } from './pixels';

export type PersonId = 'front' | 'records' | 'business' | 'value' | 'numbers' | 'writer';

export const PERSON_WIDTH = 16;

const HEADS: Record<PersonId, string[]> = {
  // A short bob, and a headset.
  front: [
    '....KKKKKKKK....',
    '...KAAAAAAAAK...',
    '..KAHhhHHHHHAK..',
    '..KHhHHHHHHHHK..',
    '..KHHHSSSSHHHK..',
    '.KAHHSSSSSSHHAK.',
    '.KAHSESSSSESHAK.',
    '.KAHSESSSSESHAK.',
    '..KHsSSSSSSsHAK.',
    '..KHHSSMMSSHAK..',
    '..KHHKSSSSKKHK..',
    '...KK.KssK.KK...',
  ],
  // A flat visor, for reading filings all day.
  records: [
    '................',
    '....KKKKKKKK....',
    '...KHHhhHHHHK...',
    '..KHHHHHHHHHHK..',
    '.KAAAAAAAAAAAAK.',
    'KaaaaaaaaaaaaaaK',
    '.KKSSSSSSSSSSKK.',
    '..KSSESSSSESSK..',
    '..KSSESSSSESSK..',
    '..KsSSSMMSSSsK..',
    '...KKSSSSSSKK...',
    '.....KssssK.....',
  ],
  // A big cloud of curls.
  business: [
    '...KKKKKKKKKK...',
    '..KHhHHhHHhHHK..',
    '.KHHHhHHHHHhHHK.',
    'KHhHHHHHHHHHHhHK',
    'KHHHhSSSSSShHHHK',
    'KHhHSSSSSSSSHhHK',
    'KHHHSESSSSESHHHK',
    'KHhHSESSSSESHhHK',
    '.KHHsSSSSSSsHHK.',
    '..KKKSSMMSSKKK..',
    '.....KSSSSK.....',
    '.....KssssK.....',
  ],
  // A shiny head, glasses and a full beard.
  value: [
    '................',
    '.....KKKKKK.....',
    '...KKSSSSSSKK...',
    '..KSSWWSSSSSSK..',
    '..KSWSSSSSSSSK..',
    '..KSGGGSSGGGSK..',
    '.KSGWEGGGGEWGSK.',
    '..KSGGGSSGGGSK..',
    '..KHHSSSSSSHHK..',
    '..KHHHHMMHHHHK..',
    '...KHhHHHHhHK...',
    '....KKHHHHKK....',
  ],
  // A bun on top, and round glasses.
  numbers: [
    '.....KKKKKK.....',
    '....KHhhHHHK....',
    '....KHhHHHHK....',
    '...KAAAAAAAAK...',
    '..KHHhHHHHHHHK..',
    '..KHHSSSSSSHHK..',
    '..KGGGGSSGGGGK..',
    '..KGWEGGGGEWGK..',
    '..KGGGGSSGGGGK..',
    '..KsSSSMMSSSsK..',
    '...KKSSSSSSKK...',
    '.....KssssK.....',
  ],
  // Hair swept to one side, and a pencil behind the ear.
  writer: [
    '.....KKKKKKK....',
    '...KKHHHHHHHK...',
    '..KHHHhhhHHHHK..',
    '.KHHHhHHHHHHHKK.',
    '.KHHhHHHHHSSKAAK',
    '.KHHHHSSSSSSAAK.',
    '.KHHSESSSSEAAK..',
    '.KHHSESSSSESK...',
    '.KHhsSSSSSSsK...',
    '.KHHKSSMMSSK....',
    '.KHhHKSSSSK.....',
    '..KKK.KssK......',
  ],
};

const BODY = [
  '....KKCssCKK....',
  '..KKCCCssCCCKK..',
  '.KCCCCCAACCCCCK.',
  '.KCcCCCAACCCcCK.',
  '.KCcCCCAaCCCcCK.',
  '.KCcCCCCCCCCcCK.',
  '.KCcCCCCCCCCcCK.',
];

/** Skin, hair and clothes, which belong to one person. */
export const COLOURS: Record<PersonId, Record<string, string>> = {
  front: { S: '#e0a070', s: '#b97650', H: '#5b2e3f', h: '#8a4a58', C: '#4f8fe0', c: '#3566a8', A: '#f2f4ff', a: '#a9b3d6' },
  records: { S: '#f4c9a0', s: '#cf9670', H: '#b8622f', h: '#e0904f', C: '#e9e2cf', c: '#b9ad8f', A: '#3fae7a', a: '#23734f' },
  business: { S: '#8a5136', s: '#653626', H: '#2e2030', h: '#5a4058', C: '#e2574c', c: '#a5383c', A: '#ffd866', a: '#c99a35' },
  value: { S: '#b97a50', s: '#8c5438', H: '#70707e', h: '#a3a3b0', C: '#5a4b8c', c: '#3d3265', A: '#e8e4f5', a: '#a79fc9' },
  numbers: { S: '#edb98a', s: '#c28860', H: '#23283f', h: '#4a5580', C: '#3aa7a0', c: '#247370', A: '#ff8fb0', a: '#c25a7f' },
  writer: { S: '#c98d62', s: '#9c6444', H: '#d9c25a', h: '#fff0a0', C: '#f29b4b', c: '#b86a2c', A: '#ffe04f', a: '#c79a2a' },
};

/** The same for everyone. */
export const FIXED: Record<string, string> = { E: '#1b1426', M: '#8d3b45', W: '#ffffff', G: '#2c3350' };

export const POSES = ['idle', 'working', 'done', 'problem'] as const;
export type Pose = (typeof POSES)[number];

export function drawPerson(
  ctx: Pixels,
  id: PersonId,
  centre: number,
  deskTop: number,
  pose: Pose,
  frame: number
) {
  const colours: Record<string, string> = { ...FIXED, ...COLOURS[id], K: PALETTE.ink };
  const left = centre - PERSON_WIDTH / 2;
  // Each person breathes at their own time, so that the office is not in step.
  const offset = id.charCodeAt(0) * 7;
  const busy = pose === 'working';
  const bob = busy ? frame % 2 : pose === 'done' ? (Math.floor(frame / 2) % 2) * 2 : Math.floor((frame + offset) / 9) % 2;
  const blink = (frame + offset) % 37 < 2 && pose !== 'problem';
  const top = deskTop - HEADS[id].length - BODY.length + 3 + (pose === 'done' ? -bob : bob);

  const put = (x: number, y: number, w: number, h: number, colour: string) => {
    ctx.fillStyle = colour;
    ctx.fillRect(left + x, y, w, h);
  };
  const rows = (art: string[], y: number) => {
    art.forEach((row, r) => {
      row.split('').forEach((letter, x) => {
        if (letter === '.') return;
        let colour = colours[letter];
        if (letter === 'E' && blink) {
          // Eyes are two pixels tall, and close to one. Behind glasses they are
          // one pixel, and close completely.
          colour = art[r + 1]?.[x] === 'E' ? colours.S : art[r - 1]?.[x] === 'E' ? colours.E : colours.s;
        }
        put(x, y + r, 1, 1, colour);
      });
    });
  };

  const shoulder = top + HEADS[id].length + 1;
  rows(BODY, top + HEADS[id].length);
  rows(HEADS[id], top);

  const arm = (x: number, y: number, h: number) => {
    put(x - 1, y - 1, 4, h + 2, colours.K);
    put(x, y, 2, h, colours.C);
  };
  const hand = (x: number, y: number) => {
    put(x - 1, y - 1, 4, 4, colours.K);
    put(x, y, 2, 2, colours.S);
  };
  if (pose === 'done') {
    // Both arms in the air.
    arm(-1, shoulder - 8, 10);
    arm(15, shoulder - 8, 10);
    hand(-1, shoulder - 11);
    hand(15, shoulder - 11);
  } else if (pose === 'problem') {
    // Hands on the head, and a drop of sweat.
    arm(-1, shoulder - 4, 6);
    arm(15, shoulder - 4, 6);
    hand(0, shoulder - 7);
    hand(14, shoulder - 7);
    const drop = frame % 6;
    put(17, top + 1 + drop, 2, 3, PALETTE.sweat);
    put(17, top + drop, 1, 1, PALETTE.sweat);
  } else {
    const lift = busy ? frame % 2 : 0;
    hand(2, deskTop + 1 - lift);
    hand(12, deskTop + 1 - (busy ? 1 - lift : 0));
  }
}

/** For a test: every row of every drawing must be the same width. */
export const ALL_ART: Record<string, string[]> = { ...HEADS, body: BODY };
