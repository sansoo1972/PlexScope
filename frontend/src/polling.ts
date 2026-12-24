export const POLLING_INTERVALS = [5, 10, 15, 30, 60, 300] as const;

export function millisecondsUntilPoll(
  seconds: number,
  now = Date.now(),
): number {
  const interval = seconds * 1000;
  return Math.max(1, (Math.floor(now / interval) + 1) * interval - now);
}
