import { useEffect, useState } from 'react';
import { z } from 'zod';
import { POLLING_INTERVALS } from './polling';

const preference = z.object({
  interval_seconds: z
    .number()
    .int()
    .refine((value) =>
      POLLING_INTERVALS.some((interval) => interval === value),
    ),
  allowed_intervals: z.array(z.number().int()),
  next_poll_at: z.string().datetime(),
});

export function usePolling() {
  const [interval, setInterval] = useState(60);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => {
    const controller = new AbortController();
    void fetch('/api/settings/polling', {
      signal: controller.signal,
      cache: 'no-store',
    })
      .then(async (response) => {
        if (!response.ok) throw new Error();
        const next = preference.parse(await response.json());
        if (!controller.signal.aborted) setInterval(next.interval_seconds);
      })
      .catch(() => {
        if (!controller.signal.aborted)
          setError('Polling preferences could not be loaded.');
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, []);
  async function save(seconds: number) {
    setSaving(true);
    setError('');
    try {
      const response = await fetch('/api/settings/polling', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ interval_seconds: seconds }),
      });
      if (!response.ok) throw new Error();
      setInterval(preference.parse(await response.json()).interval_seconds);
    } catch {
      setError(
        'Polling change could not be saved; the previous schedule remains active.',
      );
    } finally {
      setSaving(false);
    }
  }
  return { interval, accept: setInterval, save, loading, saving, error };
}
