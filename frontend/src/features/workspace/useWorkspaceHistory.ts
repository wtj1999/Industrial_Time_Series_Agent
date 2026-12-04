import { useCallback, useEffect, useRef, useState } from 'react';
import { errorMessage, listSpaces, type SpaceSummary } from './api';

export interface WorkspaceHistory {
  spaces: SpaceSummary[] | null;
  loading: boolean;
  error: string;
  refresh: () => Promise<void>;
}

export function useWorkspaceHistory(): WorkspaceHistory {
  const [spaces, setSpaces] = useState<SpaceSummary[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const request = useRef<AbortController | null>(null);

  const refresh = useCallback(async () => {
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    setLoading(true);
    setError('');
    try {
      const result = await listSpaces(controller.signal);
      if (!Array.isArray(result)) throw new Error('历史工作列表格式不正确');
      if (!controller.signal.aborted) {
        setSpaces(result.sort((left, right) => right.updated_at.localeCompare(left.updated_at)));
      }
    } catch (err) {
      if (!controller.signal.aborted) setError(errorMessage(err));
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
    return () => request.current?.abort();
  }, [refresh]);

  return { spaces, loading, error, refresh };
}
