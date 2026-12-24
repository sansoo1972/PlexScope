import { useEffect, useState } from 'react';
import { millisecondsUntilPoll } from './polling';
import { resourceStateSchema } from './api';
import type { ResourceState } from './api';

export function useLiveResources() {
  const [state, setState] = useState<ResourceState | null>(null);
  const [stale, setStale] = useState(true);
  const [connected, setConnected] = useState(false);
  useEffect(() => {
    let stopped = false;
    let interval = 60;
    let socket: WebSocket | undefined;
    let retry: ReturnType<typeof setTimeout>;
    let poll: ReturnType<typeof setTimeout>;
    let watchdog: ReturnType<typeof setTimeout>;
    const controller = new AbortController();
    const accept = (value: unknown) => {
      const next = resourceStateSchema.parse(value);
      if (stopped) return;
      setState((previous) =>
        !previous?.latest ||
        !next.latest ||
        next.latest.timestamp >= previous.latest.timestamp
          ? next
          : previous,
      );
      interval = next.sample_seconds;
      setStale(false);
      scheduleFallback();
      clearTimeout(watchdog);
      watchdog = setTimeout(
        () => setStale(true),
        Math.max(8000, next.sample_seconds * 3500),
      );
    };
    async function fallback() {
      if (socket?.readyState !== WebSocket.OPEN) {
        try {
          const response = await fetch('/api/resources/current', {
            signal: controller.signal,
            cache: 'no-store',
          });
          if (!response.ok) throw new Error('Resource API unavailable');
          accept(await response.json());
        } catch {
          if (!stopped) setStale(true);
        }
      }
      if (!stopped) scheduleFallback();
    }
    function scheduleFallback() {
      clearTimeout(poll);
      poll = setTimeout(fallback, millisecondsUntilPoll(interval));
    }
    function connect() {
      if (stopped) return;
      socket = new WebSocket(
        `${location.protocol === 'https:' ? 'wss:' : 'ws:'}//${location.host}/api/resources/ws`,
      );
      socket.onopen = () => {
        if (!stopped) setConnected(true);
      };
      socket.onmessage = (event) => {
        try {
          accept(JSON.parse(event.data));
        } catch {
          setStale(true);
          socket?.close();
        }
      };
      socket.onclose = () => {
        if (!stopped) {
          setConnected(false);
          retry = setTimeout(connect, 3000);
        }
      };
      socket.onerror = () => socket?.close();
    }
    connect();
    void fallback();
    return () => {
      stopped = true;
      controller.abort();
      clearTimeout(retry);
      clearTimeout(poll);
      clearTimeout(watchdog);
      socket?.close();
    };
  }, []);
  return { state, stale, connected };
}
