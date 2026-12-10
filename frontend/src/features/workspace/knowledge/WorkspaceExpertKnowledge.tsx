import { useEffect, useState } from 'react';
import { BookOpen, Plus, Trash2 } from 'lucide-react';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { IconButton } from '@/components/ui/IconButton';
import { Spinner } from '@/components/ui/Spinner';
import { errorMessage } from '../api';
import { WorkspaceResourceDrawer } from '../WorkspaceResourceDrawer';
import { MAX_EXPERT_KNOWLEDGE, listSelectedKnowledge, type SelectableKnowledge } from './api';
import { KnowledgePagination, KnowledgeSearch, useKnowledgePage } from './KnowledgeListControls';

export function WorkspaceExpertKnowledge({ ids, onChange }: { ids: string[]; onChange?: (ids: string[]) => void }) {
  const [picker, setPicker] = useState(false);
  const [selected, setSelected] = useState<SelectableKnowledge[]>([]);
  const [loading, setLoading] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [error, setError] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    setError('');
    setLoading(ids.length > 0);
    if (ids.length) void listSelectedKnowledge(ids, controller.signal).then(result => {
      if (!controller.signal.aborted) setSelected(result);
    }).catch(err => {
      if (!controller.signal.aborted) setError(errorMessage(err));
    }).finally(() => {
      if (!controller.signal.aborted) setLoading(false);
    });
    return () => controller.abort();
  }, [ids, attempt]);

  return <section className="space-y-2" aria-label="知识库列表">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h4 className="text-sm font-semibold text-steel-900">知识库列表（{ids.length}）</h4>
      {onChange && <Button type="button" size="sm" variant="ghost" disabled={ids.length >= MAX_EXPERT_KNOWLEDGE}
        onClick={() => setPicker(true)}><Plus size={14} aria-hidden="true" /> 添加知识库</Button>}
    </div>
    {error && <div role="alert" className="flex items-center gap-2 rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700">
      {error}<Button type="button" size="sm" variant="secondary" onClick={() => setAttempt(value => value + 1)}>重试</Button>
    </div>}
    {ids.length === 0 ? <p className="rounded-lg border border-dashed border-steel-200 px-3 py-2 text-xs text-steel-500">
      此专家暂未添加知识库。
    </p> : <ul className="divide-y divide-steel-200 overflow-hidden rounded-xl border border-steel-200 bg-steel-50/70">
      {ids.map(id => {
        const base = selected.find(item => item.id === id);
        const label = base?.title ?? (loading ? '正在加载…' : error ? '知识库信息暂不可用' : '知识库已删除或不可选用');
        return <li key={id} className="flex items-center gap-2 px-3 py-2 text-xs text-steel-700">
          <BookOpen size={15} className="shrink-0 text-brand-600" aria-hidden="true" />
          <span className="min-w-0 flex-1 break-words font-medium">{label}</span>
          {base && <span className="shrink-0 text-steel-500">{'collection' in base ? '内置知识' : `${base.ready_count} 个已索引`}</span>}
          {onChange && <IconButton type="button" title={`移除 ${label}`} onClick={() => onChange(ids.filter(value => value !== id))}>
            <Trash2 size={14} className="text-rose-700" aria-hidden="true" />
          </IconButton>}
        </li>;
      })}
    </ul>}
    {picker && onChange && <ExpertKnowledgePicker ids={ids} onClose={() => setPicker(false)} onPick={base => {
      setSelected(current => [...current, base]);
      onChange([...ids, base.id]);
    }} />}
  </section>;
}

function ExpertKnowledgePicker({ ids, onPick, onClose }: {
  ids: string[]; onPick: (base: SelectableKnowledge) => void; onClose: () => void;
}) {
  const [source, setSource] = useState<'mine' | 'builtin'>('mine');
  const [query, setQuery] = useState('');
  const [offset, setOffset] = useState(0);
  const [attempt, setAttempt] = useState(0);
  const { page, error } = useKnowledgePage(source, query, offset, attempt);
  const bases = page?.items.filter((item): item is SelectableKnowledge => !('installed_id' in item)) ?? [];

  return <WorkspaceResourceDrawer title="添加知识库" onClose={onClose} footer={
    <Button type="button" size="sm" onClick={onClose}>完成</Button>
  }>
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <select value={source} aria-label="知识来源" className="rounded-lg border border-steel-200 bg-white px-2 py-2 text-xs text-steel-700"
          onChange={event => { setSource(event.target.value === 'builtin' ? 'builtin' : 'mine'); setQuery(''); setOffset(0); }}>
          <option value="mine">我的知识</option>
          <option value="builtin">内置知识</option>
        </select>
        <KnowledgeSearch value={query} onChange={value => { setQuery(value); setOffset(0); }} />
      </div>
      {ids.length >= MAX_EXPERT_KNOWLEDGE && <p role="status" className="text-xs text-steel-600">每位专家最多添加 {MAX_EXPERT_KNOWLEDGE} 个知识库。</p>}
      {error && <div role="alert" className="flex items-center gap-2 rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700">
        {error}<Button type="button" size="sm" variant="secondary" onClick={() => setAttempt(value => value + 1)}>重试</Button>
      </div>}
      {!page && !error && <div className="grid h-28 place-items-center"><Spinner className="h-5 w-5" label="加载知识库" /></div>}
      {page && <>
        {bases.length ? <ul className="divide-y divide-steel-100 rounded-xl border border-steel-200">
          {bases.map(base => <li key={base.id} className="flex items-start gap-2 p-3">
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-1.5">
                <h4 className="break-words text-sm font-semibold text-steel-800">{base.title}</h4>
                {'installed_from' in base && base.installed_from && <Badge>市场安装</Badge>}
              </div>
              <p className="text-[11px] text-steel-500">{'collection' in base ? 'Milvus 集合' : `${base.author} · ${base.ready_count} 个已索引`}</p>
              {base.description && <p className="mt-1 line-clamp-2 break-words text-xs leading-5 text-steel-600">{base.description}</p>}
            </div>
            <Button type="button" size="sm" variant="subtle" aria-label={`添加 ${base.title}`}
              disabled={ids.includes(base.id) || ids.length >= MAX_EXPERT_KNOWLEDGE} onClick={() => onPick(base)}>
              {ids.includes(base.id) ? '已添加' : <><Plus size={14} aria-hidden="true" /> 添加</>}
            </Button>
          </li>)}
        </ul> : <p className="rounded-xl border border-dashed border-steel-200 p-4 text-center text-sm text-steel-500">
          {query.trim() ? '没有找到符合条件的知识库。' : '这里暂无可选知识库。'}
        </p>}
        <KnowledgePagination offset={offset} hasMore={page.has_more} onChange={setOffset} />
      </>}
    </div>
  </WorkspaceResourceDrawer>;
}
