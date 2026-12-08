import { useRef, useState, type ReactNode } from 'react';
import { Bot, Check, Pencil, Plus, Search } from 'lucide-react';
import { Button } from '@/components/ui/Button';
import { Spinner } from '@/components/ui/Spinner';
import {
  errorMessage, removeExpert, saveCollaboration, saveExpert,
  type WorkspaceCollaboration, type WorkspaceExpert, type WorkspaceExpertDefinition,
} from './api';
import { useWorkspaceCatalog } from './useWorkspaceCatalog';
import { WorkspaceExpertEditor } from './WorkspaceExpertEditor';

export function WorkspaceCatalogPanel({ spaceId, active, revision }: {
  spaceId: string;
  active: boolean;
  revision: number;
}) {
  const { catalog, setCatalog, loading, loadError, retry } = useWorkspaceCatalog(spaceId, revision);
  const [query, setQuery] = useState('');
  const [working, setWorking] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [editor, setEditor] = useState<WorkspaceExpert | 'new' | null>(null);
  const mutation = useRef(false);
  const disabled = active || loading || working || !!loadError;
  const editorExpert = editor && editor !== 'new' ? editor : undefined;
  const needle = query.trim().toLowerCase();
  const matches = (item: { id: string; title: string; description: string }) =>
    [item.id, item.title, item.description].some(value => value.toLowerCase().includes(needle));
  const visibleExperts = catalog?.experts.filter(matches) ?? [];

  const commit = async (
    update: (current: WorkspaceCollaboration) => Promise<WorkspaceCollaboration>,
    message: string,
    onSaved?: () => void,
  ) => {
    if (!catalog || disabled || mutation.current) return;
    mutation.current = true;
    setWorking(true);
    setError('');
    setNotice('');
    try {
      setCatalog(await update(catalog));
      setNotice(message);
      onSaved?.();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      mutation.current = false;
      setWorking(false);
    }
  };

  const toggle = (item: WorkspaceExpert, enabled: boolean) =>
    commit(current => {
      const selected = current.settings.expert_ids;
      const ids = enabled ? selected.filter(id => id !== item.id) : [...selected, item.id];
      return saveCollaboration(spaceId, { ...current.settings, expert_ids: ids });
    }, `${enabled ? '已停用' : '已启用'}「${item.title}」。`);

  const persistExpert = (definition: WorkspaceExpertDefinition) => commit(async current => {
    const saved = await saveExpert(spaceId, definition, editorExpert?.id);
    setQuery(saved.title);
    return {
      ...current,
      experts: editorExpert ? current.experts.map(item => item.id === saved.id ? saved : item) : [...current.experts, saved],
    };
  }, editorExpert ? '专家已更新。' : '已创建专家，可在卡片上启用。', () => setEditor(null));

  const deleteExpert = (expert: WorkspaceExpert) => commit(async current => {
    await removeExpert(spaceId, expert.id);
    return {
      ...current,
      experts: current.experts.filter(item => item.id !== expert.id),
      settings: { ...current.settings, expert_ids: current.settings.expert_ids.filter(id => id !== expert.id) },
    };
  }, `已移除「${expert.title}」。`, () => setEditor(null));

  const selectExpert = (expert: WorkspaceExpert | 'new') => {
    setError('');
    setNotice('');
    setEditor(expert);
  };

  return (
    <section className="surface flex min-h-0 flex-1 flex-col overflow-hidden" aria-label="协作专家">
      <header className="shrink-0 space-y-3 border-b border-steel-100 px-4 py-3 sm:px-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex min-w-0 items-start gap-3">
            <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-brand-50 text-brand-600">
              <Bot size={18} aria-hidden="true" />
            </span>
            <div>
              <h3 className="text-sm font-semibold text-steel-900">协作专家</h3>
              <p className="mt-0.5 text-xs leading-5 text-steel-600">为当前空间启用参与分工的专家。账号下的专家也可以加入团队。</p>
            </div>
          </div>
          <Button type="button" size="sm" variant="secondary" disabled={!catalog || disabled} onClick={() => selectExpert('new')}>
            <Plus size={14} aria-hidden="true" /> 添加专家
          </Button>
        </div>
        <div className="flex flex-wrap items-center gap-2.5">
          <label className="flex h-8 min-w-[150px] flex-1 items-center gap-2 rounded-lg border border-steel-200 bg-white px-2.5 text-steel-500 focus-within:border-brand-500 sm:max-w-xs">
            <Search size={14} aria-hidden="true" />
            <input className="w-full min-w-0 bg-transparent text-xs text-steel-800 outline-none"
              aria-label="搜索专家" placeholder="搜索名称或专长"
              value={query} onChange={event => setQuery(event.target.value)} />
          </label>
        </div>
        {active && <p className="text-xs text-steel-500">任务结束后可修改专家。</p>}
        {catalog?.settings.mode === 'solo' && <p className="text-xs text-steel-500">当前为独立执行模式，专家会在切换到协作模式后参与任务。</p>}
        {(loadError || (!editor && error)) && <div role="alert" className="flex flex-wrap items-center gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
          <p>{loadError || error}</p>
          {loadError && <Button type="button" size="sm" variant="secondary" onClick={retry}>重试</Button>}
        </div>}
        {notice && <p role="status" className="text-xs text-brand-700">{notice}</p>}
      </header>
      <div className="min-h-0 flex-1 overflow-auto bg-steel-50/60 px-4 py-4 sm:px-5">
        {catalog ? (
          <>
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2 text-xs text-steel-500">
              <span>{visibleExperts.length} 项</span>
              <span>当前空间已启用 {catalog.settings.expert_ids.length} 项</span>
            </div>
            {visibleExperts.length ? (
              <ul className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
                {visibleExperts.map(expert => {
                  const enabled = catalog.settings.expert_ids.includes(expert.id);
                  const source = expert.profile ? '我的专家' : expert.custom ? '空间自定义' : '平台内置';
                  return <ResourceCard key={expert.id} icon={Bot} title={expert.title} metadata={`${expert.executes ? '可执行' : '只读'} · ${source}`}
                    description={expert.description} enabled={enabled}>
                    {expert.custom && <Button type="button" size="sm" variant="ghost" aria-label={`编辑专家 ${expert.title}`}
                      disabled={disabled} onClick={() => selectExpert(expert)}><Pencil size={14} aria-hidden="true" /> 编辑</Button>}
                    <div className="ml-auto"><EnableButton title={expert.title} enabled={enabled} disabled={disabled}
                      onClick={() => void toggle(expert, enabled)} /></div>
                  </ResourceCard>;
                })}
              </ul>
            ) : <p className="rounded-xl border border-dashed border-steel-200 bg-white px-4 py-8 text-center text-xs text-steel-600">
              没有符合当前搜索的专家。
            </p>}
          </>
        ) : !loadError && <div className="grid min-h-32 place-items-center"><Spinner className="h-5 w-5" label="加载协作专家" /></div>}
      </div>
      {editor && <WorkspaceExpertEditor expert={editorExpert} busy={working || active} error={error}
        onSave={values => void persistExpert(values)} onClose={() => { setError(''); setEditor(null); }}
        onRemove={editorExpert ? () => void deleteExpert(editorExpert) : undefined} />}
    </section>
  );
}

function EnableButton({ title, enabled, disabled, onClick }: {
  title: string; enabled: boolean; disabled: boolean; onClick: () => void;
}) {
  const action = enabled ? '停用' : '启用';
  return <Button type="button" size="sm" variant={enabled ? 'secondary' : 'subtle'}
    aria-label={`${action} ${title}`} disabled={disabled} onClick={onClick}>{action}</Button>;
}

export function ResourceCard({ icon: Icon, title, metadata, description, enabled, reference, highlighted, children }: {
  icon: typeof Bot;
  title: string;
  metadata: string;
  description: string;
  enabled?: boolean;
  reference?: boolean;
  highlighted?: boolean;
  children: ReactNode;
}) {
  return (
    <li data-highlighted={highlighted || undefined}
      className={`flex min-w-0 flex-col rounded-xl border bg-white transition-colors ${highlighted ? 'border-brand-300 ring-1 ring-brand-200' : 'border-steel-200 hover:border-brand-200'}`}>
      <div className="flex flex-1 flex-col gap-2 px-3.5 py-3.5">
        <div className="flex items-start gap-2.5">
          <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-brand-50 text-brand-600">
            <Icon size={17} aria-hidden="true" />
          </span>
          <div className="min-w-0 flex-1">
            <h4 className="break-words text-sm font-semibold text-steel-900">{title}</h4>
            <p className="mt-0.5 text-[11px] text-steel-500">{metadata}</p>
          </div>
          {(enabled || reference) && <span className={`inline-flex shrink-0 items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] ${reference ? 'bg-steel-100 text-steel-600' : 'bg-brand-50 text-brand-700'}`}>
            {enabled && <Check size={11} aria-hidden="true" />}{reference ? '仅参考' : '已启用'}
          </span>}
        </div>
        <p className="line-clamp-3 break-words text-xs leading-5 text-steel-600" title={description}>{description}</p>
      </div>
      <div className="flex min-h-12 flex-wrap items-center gap-1 border-t border-steel-100 px-2.5 py-1.5">{children}</div>
    </li>
  );
}
