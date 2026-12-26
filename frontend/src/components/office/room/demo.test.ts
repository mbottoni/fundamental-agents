import { describe, expect, it } from 'vitest';
import { DEMO_COMPANY, DEMO_LENGTH, demoView } from './demo';
import { STEPS } from './story';

describe('the home page demo', () => {
  it('starts at the front desk with nothing done', () => {
    const first = demoView(0);
    expect(first.poses.front).toBe('working');
    expect(Object.values(first.states)).toEqual(STEPS.map(() => 'waiting'));
    expect(first.sentence).toContain(DEMO_COMPANY);
  });

  it('has one person working at a time, after the ones before have finished', () => {
    for (let at = 1; at <= STEPS.length; at += 1) {
      const { poses, states, folder } = demoView(at);
      expect(Object.values(poses).filter((pose) => pose === 'working')).toHaveLength(1);
      expect(STEPS.map((step) => states[step])).toEqual(
        STEPS.map((_, i) => (i < at - 1 ? 'done' : i === at - 1 ? 'working' : 'waiting'))
      );
      expect(poses[folder.to]).toBe('working');
    }
  });

  it('ends with the report ready and nobody working', () => {
    const last = demoView(DEMO_LENGTH - 1);
    expect(Object.values(last.states)).toEqual(STEPS.map(() => 'done'));
    expect(Object.values(last.poses)).not.toContain('working');
    expect(last.sentence).toBe(`The report on ${DEMO_COMPANY} is ready.`);
  });
});
