import { useEffect, useState } from 'react';
import { errorMessage, readCollaboration, type WorkspaceCollaboration } from './api';

export function useWorkspaceCatalog(spaceId: string, revision = 0) {
  const [catalog, setCatalog] = useState<WorkspaceCollaboration | null>(null);
  const [loadError, setLoadError] = useState('');
  const [loading, setLoading] = useState(true);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setLoadError('');
    void readCollaboration(spaceId, controller.signal).then(result => {
      if (!controller.signal.aborted) setCatalog(result);
    }).catch(err => {
      if (!controller.signal.aborted) setLoadError(errorMessage(err));
    }).finally(() => {
      if (!controller.signal.aborted) setLoading(false);
    });
    return () => controller.abort();
  }, [spaceId, revision, attempt]);

  return { catalog, setCatalog, loading, loadError, retry: () => setAttempt(value => value + 1) };
}
