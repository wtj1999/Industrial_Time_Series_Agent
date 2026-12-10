import { useEffect, useState } from 'react';
import { Search } from 'lucide-react';
import { Button } from '@/components/ui/Button';
import { errorMessage } from '../api';
import { KNOWLEDGE_PAGE_SIZE, listKnowledge, type KnowledgePage, type KnowledgeScope } from './api';

export function useKnowledgePage(scope: KnowledgeScope, query: string, offset: number, revision: number) {
  const [page, setPage] = useState<KnowledgePage | null>(null);
  const [error, setError] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    setPage(null);
    setError('');
    void listKnowledge(scope, query, offset, controller.signal).then(result => {
      if (!controller.signal.aborted) setPage(result);
    }).catch(err => {
      if (!controller.signal.aborted) setError(errorMessage(err));
    });
    return () => controller.abort();
  }, [scope, query, offset, revision]);

  return { page, error };
}

export function KnowledgeSearch({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  return <label className="flex h-8 min-w-[140px] flex-1 items-center gap-2 rounded-lg border border-steel-200 bg-white px-2.5 text-steel-500 focus-within:border-brand-500 sm:max-w-xs">
    <Search size={14} aria-hidden="true" />
    <input type="search" value={value} maxLength={200} aria-label="搜索知识库" placeholder="搜索名称、说明或作者"
      onChange={event => onChange(event.target.value)} className="w-full min-w-0 bg-transparent text-xs text-steel-800 outline-none" />
  </label>;
}

export function KnowledgePagination({ offset, hasMore, onChange }: {
  offset: number; hasMore: boolean; onChange: (value: number) => void;
}) {
  if (!offset && !hasMore) return null;
  return <div className="mt-3 flex justify-center gap-2">
    <Button type="button" size="sm" variant="secondary" disabled={!offset} onClick={() => onChange(offset - KNOWLEDGE_PAGE_SIZE)}>上一页</Button>
    <Button type="button" size="sm" variant="secondary" disabled={!hasMore} onClick={() => onChange(offset + KNOWLEDGE_PAGE_SIZE)}>下一页</Button>
  </div>;
}
