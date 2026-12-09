import { useEffect, useState } from 'react';
import { Search, X } from 'lucide-react';
import { Button } from '@/components/ui/Button';
import { Spinner } from '@/components/ui/Spinner';
import { ADMIN_PAGE_SIZE, adminError, readRecipients, type Recipient } from './api';

export function RecipientPicker({ active, selected, onSelect }: {
  active: boolean;
  selected: Recipient[];
  onSelect: (user: Recipient) => void;
}) {
  const [query, setQuery] = useState('');
  const [offset, setOffset] = useState(0);
  const [revision, setRevision] = useState(0);
  const [page, setPage] = useState<{ items: Recipient[]; has_more: boolean }>();
  const [error, setError] = useState('');

  useEffect(() => {
    if (!active) return;
    const abort = new AbortController();
    setPage(undefined);
    setError('');
    const delay = window.setTimeout(() => {
      void readRecipients(query, offset, abort.signal).then(result => {
        if (!abort.signal.aborted) setPage(result);
      }).catch(err => {
        if (!abort.signal.aborted) setError(adminError(err));
      });
    }, query ? 220 : 0);
    return () => { abort.abort(); window.clearTimeout(delay); };
  }, [active, offset, query, revision]);

  return <div className="rounded-xl border border-steel-200 p-3">
    <label className="flex items-center gap-2 rounded-lg border border-steel-200 px-3 focus-within:border-brand-400">
      <Search size={16} className="shrink-0 text-steel-500" aria-hidden="true" />
      <span className="sr-only">搜索用户名或邮箱</span>
      <input type="search" placeholder="搜索用户名或邮箱" value={query} maxLength={254}
        onChange={event => { setQuery(event.target.value); setOffset(0); }}
        className="h-9 min-w-0 flex-1 bg-transparent text-sm outline-none" />
    </label>
    {selected.length > 0 && <div className="mt-2 flex flex-wrap gap-1.5" aria-label="已选收件人">
      {selected.map(user => <button type="button" key={user.user_id} onClick={() => onSelect(user)} aria-label={`移除${user.username}`}
        className="inline-flex min-w-0 items-center gap-1 rounded-md bg-brand-50 px-2 py-1 text-xs text-brand-700 hover:bg-brand-100 focus-visible:outline-brand-500">
        <span className="truncate">{user.username}</span><X size={13} className="shrink-0" aria-hidden="true" />
      </button>)}
    </div>}
    <div className="mt-2 max-h-52 overflow-y-auto">
      {error ? <div className="flex flex-wrap items-center gap-2 p-1 text-xs text-rose-700" role="alert">
        {error}<Button type="button" size="sm" variant="ghost" onClick={() => setRevision(value => value + 1)}>重试</Button>
      </div> : !page ? <div className="py-3 text-center"><Spinner label="加载收件人…" /></div> : page.items.length === 0 ? (
        <p className="px-2 py-3 text-sm text-steel-500">没有匹配的账户。</p>
      ) : page.items.map(user => <label key={user.user_id} className="flex min-w-0 items-center gap-2 rounded-md px-2 py-2 text-sm hover:bg-steel-50">
        <input type="checkbox" checked={selected.some(item => item.user_id === user.user_id)} disabled={!user.email_hint}
          onChange={() => onSelect(user)} className="h-4 w-4 shrink-0 accent-brand-600" />
        <span className="min-w-0 flex-1 break-words text-steel-900">{user.username}</span>
        <span className="max-w-[50%] break-all text-right text-xs text-steel-500">{user.email_hint ?? '未绑定邮箱'}</span>
      </label>)}
    </div>
    {(offset > 0 || page?.has_more) && <div className="mt-2 flex justify-end gap-1 border-t border-steel-100 pt-2">
      <Button type="button" size="sm" variant="ghost" disabled={!offset} onClick={() => setOffset(offset - ADMIN_PAGE_SIZE)}>上一页</Button>
      <Button type="button" size="sm" variant="ghost" disabled={!page?.has_more} onClick={() => setOffset(offset + ADMIN_PAGE_SIZE)}>下一页</Button>
    </div>}
  </div>;
}
