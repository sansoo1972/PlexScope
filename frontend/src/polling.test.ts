import { describe, expect, it } from 'vitest';
import { millisecondsUntilPoll } from './polling';

describe('clock-aligned polling', () => {
  it('defaults a minute cadence to the next :00, even at an exact boundary', () => {
    expect(millisecondsUntilPoll(60, 120000)).toBe(60000);
    expect(millisecondsUntilPoll(60, 121500)).toBe(58500);
    expect(millisecondsUntilPoll(60, 179999)).toBe(1);
  });
  it('does not drift when a fetch takes several seconds', () => {
    expect(millisecondsUntilPoll(60, 185000)).toBe(55000);
  });
  it('aligns faster and slower choices to their clock boundaries', () => {
    expect(millisecondsUntilPoll(15, 121000)).toBe(14000);
    expect(millisecondsUntilPoll(300, 310000)).toBe(290000);
  });
});
