import { useEffect, useRef, useState } from 'react';
import type { WildDeckResult, WildModelResult } from '../api';

type Failure = Extract<WildDeckResult | WildModelResult, { ok: false }>;

export function useWildLibrary<Action, Library extends { ok: true }>(
  request: (action: Action | { action: 'list' }) => Promise<Library | Failure>,
  onSuccess: (action: Action | { action: 'list' }) => void,
) {
  const [library, setLibrary] = useState<Library>();
  const [error, setError] = useState<Failure>();
  const [busy, setBusy] = useState(false);
  const sequence = useRef(0);

  const apply = async (action: Action | { action: 'list' }) => {
    const current = ++sequence.current;
    setBusy(true);
    setError(undefined);
    try {
      const result = await request(action);
      if (sequence.current !== current) return;
      if (!result.ok) {
        setError(result);
        return;
      }
      setLibrary(result);
      onSuccess(action);
    } catch (err) {
      if (sequence.current === current) {
        setError({ ok: false, error: err instanceof Error ? err.message : '读取狂野配置失败' });
      }
    } finally {
      if (sequence.current === current) setBusy(false);
    }
  };

  useEffect(() => {
    void apply({ action: 'list' });
    return () => { sequence.current++; };
  }, []);

  return { library, busy, error, setError, apply };
}
