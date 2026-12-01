/**
 * The colours of the office, for each mood. Every drawing uses these names, so
 * one set of art works for all of them.
 */
export const MOODS = ['cosy', 'neon', 'nineties'] as const;
export type Mood = (typeof MOODS)[number];

export const MOOD_NAMES: Record<Mood, string> = {
  cosy: 'Cosy',
  neon: 'Neon night',
  nineties: '90s office',
};

export interface Palette {
  ink: string;
  wall: string;
  wallLight: string;
  wallDark: string;
  trim: string;
  floorKind: 'boards' | 'tiles';
  floor: string;
  floorLight: string;
  floorDark: string;
  rug: string;
  rugLight: string;
  rugDark: string;
  wood: string;
  woodLight: string;
  woodDark: string;
  metal: string;
  metalLight: string;
  metalDark: string;
  skyTop: string;
  skyMid: string;
  skyLow: string;
  sun: string;
  city: string;
  cityLit: string;
  glow: string;
  paper: string;
  paperDark: string;
  folder: string;
  folderDark: string;
  leaf: string;
  leafDark: string;
  red: string;
  green: string;
  blue: string;
  yellow: string;
  screen: string;
  chair: string;
  chairDark: string;
}

const shared = {
  paper: '#fff6df',
  paperDark: '#d9c9a3',
  folder: '#f2c14e',
  folderDark: '#b9832f',
  red: '#e2574c',
  green: '#5fb760',
  blue: '#4f8fe0',
  yellow: '#ffd866',
};

export const PALETTES: Record<Mood, Palette> = {
  cosy: {
    ...shared,
    ink: '#2b1b2e',
    wall: '#d99a6c', wallLight: '#eab98a', wallDark: '#b5744f', trim: '#7a4433',
    floorKind: 'boards', floor: '#b0713f', floorLight: '#b97a47', floorDark: '#925a34',
    rug: '#3f7d78', rugLight: '#67a697', rugDark: '#2a5a5c',
    wood: '#8f5233', woodLight: '#c98850', woodDark: '#5f3427',
    metal: '#8c93a6', metalLight: '#c3cad6', metalDark: '#565c73',
    skyTop: '#5aa9d6', skyMid: '#95d0e3', skyLow: '#fbe3b0', sun: '#fff3c4',
    city: '#6f86a8', cityLit: '#ffe9a8', glow: '#ffcf6b',
    leaf: '#5da05a', leafDark: '#346b48', screen: '#8fe3d0',
    chair: '#a8474a', chairDark: '#722f3d',
  },
  neon: {
    ...shared,
    ink: '#0d0a1f',
    wall: '#33265e', wallLight: '#46357c', wallDark: '#231a46', trim: '#f0479b',
    floorKind: 'tiles', floor: '#211a40', floorLight: '#2a2250', floorDark: '#171130',
    rug: '#542a78', rugLight: '#e24da6', rugDark: '#371a56',
    wood: '#3d4276', woodLight: '#6674b8', woodDark: '#272a55',
    metal: '#5d679c', metalLight: '#98a8dc', metalDark: '#363d6b',
    skyTop: '#140d33', skyMid: '#3b1c63', skyLow: '#b5387f', sun: '#ffd9ec',
    city: '#1b1440', cityLit: '#46e6ea', glow: '#46e6ea',
    leaf: '#2fbf94', leafDark: '#16715f', screen: '#46e6ea',
    chair: '#6d3bb0', chairDark: '#43237a',
  },
  nineties: {
    ...shared,
    ink: '#22253a',
    wall: '#cfc8b4', wallLight: '#e3ddca', wallDark: '#aaa28c', trim: '#6e7f8d',
    floorKind: 'tiles', floor: '#6a8894', floorLight: '#76949f', floorDark: '#557480',
    rug: '#7a5c94', rugLight: '#e7a15b', rugDark: '#553f6d',
    wood: '#b49f7c', woodLight: '#dccba8', woodDark: '#85714f',
    metal: '#a8a995', metalLight: '#d8d8c4', metalDark: '#73756a',
    skyTop: '#6fb1d8', skyMid: '#a6d5ea', skyLow: '#e4f1ea', sun: '#ffffff',
    city: '#8fa5b5', cityLit: '#dcebf2', glow: '#fff0a6',
    leaf: '#4f9a6a', leafDark: '#2f6650', screen: '#7be0b0',
    chair: '#2f8f95', chairDark: '#1e6068',
  },
};
