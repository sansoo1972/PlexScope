import type { ResourceSample } from './api';

export function mergeSamples(
  history: ResourceSample[],
  tail: ResourceSample[],
  since: number,
): ResourceSample[] {
  const points = new Map<string, ResourceSample>();
  for (const point of [...history, ...tail]) {
    if (Date.parse(point.timestamp) >= since)
      points.set(point.timestamp, point);
  }
  return [...points.values()].sort((a, b) =>
    a.timestamp.localeCompare(b.timestamp),
  );
}

export function chartSeries(points: ResourceSample[], interval: number) {
  const result: Array<{
    time: number;
    source: string | null;
    cpu: number | null;
    ram: number | null;
    basis: string | null;
    processCount: number | null;
    memoryPercent: number | null;
  }> = [];
  let previous: ResourceSample | undefined;
  for (const point of points) {
    const time = Date.parse(point.timestamp);
    if (
      previous &&
      (time - Date.parse(previous.timestamp) >
        Math.max(interval, previous.interval_seconds, point.interval_seconds) *
          2500 ||
        previous.server_id !== point.server_id)
    ) {
      result.push({
        time: Math.min(
          time - 1,
          Date.parse(previous.timestamp) + interval * 1000,
        ),
        source: null,
        cpu: null,
        ram: null,
        basis: null,
        processCount: null,
        memoryPercent: null,
      });
    } else if (
      previous &&
      (previous.memory_basis !== point.memory_basis ||
        previous.source !== point.source)
    ) {
      result.push({
        time: time - 1,
        source: null,
        cpu: null,
        ram: null,
        basis: null,
        processCount: null,
        memoryPercent: null,
      });
    }
    result.push({
      time,
      source: point.source,
      cpu: point.cpu_percent,
      ram: point.memory_bytes == null ? null : point.memory_bytes / 1024 ** 2,
      basis: point.memory_basis,
      processCount: point.process_count,
      memoryPercent: point.memory_percent,
    });
    previous = point;
  }
  return result;
}
