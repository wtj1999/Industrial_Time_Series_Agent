import { useState } from 'react';
import { BookOpen, Download, Info, Library, Plus, RefreshCw, Store, Upload } from 'lucide-react';
import { Button } from '@/components/ui/Button';
import { IconButton } from '@/components/ui/IconButton';
import { Spinner } from '@/components/ui/Spinner';
import { errorMessage } from '../api';
import { ResourceCard } from '../WorkspaceCatalogPanel';
import { installKnowledge, type KnowledgeBase, type KnowledgePublication, type KnowledgeScope } from './api';
import { KnowledgePublicationDrawer, KnowledgeSettingsDrawer } from './KnowledgeActions';
import { KnowledgeDetailDrawer } from './KnowledgeDetailDrawer';
import { KnowledgePagination, KnowledgeSearch, useKnowledgePage } from './KnowledgeListControls';

const tabs = [
  { id: 'mine', label: '我的知识', Icon: Library },
  { id: 'builtin', label: '内置知识', Icon: BookOpen },
  { id: 'market', label: '知识市场', Icon: Store },
] as const;

const emptyText = { mine: '还没有知识库。新建知识库或从知识市场安装。',
  builtin: '暂无内置知识。', market: '暂无已发布的知识库。' };

type Drawer = { type: 'detail'; id: string; title: string; scope: KnowledgeScope }
  | { type: 'settings'; base?: KnowledgeBase }
  | { type: 'publication'; base: KnowledgeBase; fromDetail?: boolean };

export function WorkspaceKnowledgePanel() {
  const [scope, setScope] = useState<KnowledgeScope>('mine');
  const [query, setQuery] = useState('');
  const [offset, setOffset] = useState(0);
  const [revision, setRevision] = useState(0);
  const [drawer, setDrawer] = useState<Drawer | null>(null);
  const [installing, setInstalling] = useState('');
  const [actionError, setActionError] = useState('');
  const [notice, setNotice] = useState('');
  const { page, error } = useKnowledgePage(scope, query, offset, revision);

  const refresh = () => setRevision(value => value + 1);
  const select = (next: KnowledgeScope) => {
    setScope(next);
    setQuery('');
    setOffset(0);
    setActionError('');
    setNotice('');
  };

  const open = (item: { id: string; title: string }, source: KnowledgeScope) =>
    setDrawer({ type: 'detail', id: item.id, title: item.title, scope: source });
  const openInstalled = (id: string, title: string) => {
    select('mine');
    open({ id, title }, 'mine');
    refresh();
  };

  const install = async (item: KnowledgePublication) => {
    if (item.installed_id) {
      openInstalled(item.installed_id, item.title);
      return;
    }
    setInstalling(item.id);
    setActionError('');
    try {
      const base = await installKnowledge(item.id);
      openInstalled(base.id, base.title);
      setNotice('知识库已安装到「我的知识」。');
    } catch (err) {
      setActionError(errorMessage(err));
    } finally {
      setInstalling('');
    }
  };

  const closeDetail = () => { setDrawer(null); refresh(); };
  return <section aria-label="知识库中心" className="flex min-h-0 flex-1 flex-col gap-3">
    <nav aria-label="知识视图" className="surface flex shrink-0 gap-1 overflow-x-auto px-2 sm:gap-3 sm:px-4">
      {tabs.map(({ id, label, Icon }) => <button key={id} type="button" aria-pressed={scope === id} disabled={!!installing}
        onClick={() => select(id)}
        className="inline-flex shrink-0 items-center gap-1.5 border-b-2 border-transparent px-2 py-3 text-xs font-medium text-steel-600 hover:text-brand-700 focus-visible:outline-brand-500 aria-pressed:border-brand-600 aria-pressed:text-brand-700 sm:px-3 sm:text-sm">
        <Icon size={16} aria-hidden="true" />{label}
      </button>)}
    </nav>
    <div className="surface flex min-h-0 flex-1 flex-col overflow-hidden">
      <header className="shrink-0 space-y-2 border-b border-steel-100 px-4 py-3 sm:px-5">
        <div className="flex flex-wrap items-center gap-2">
          <span className="mr-auto" />
          <KnowledgeSearch value={query} onChange={value => { setQuery(value); setOffset(0); }} />
          <IconButton type="button" title="刷新知识库列表" disabled={!!installing} onClick={refresh}>
            <RefreshCw size={15} aria-hidden="true" />
          </IconButton>
          {scope === 'mine' && <Button type="button" size="sm" onClick={() => setDrawer({ type: 'settings' })}>
            <Plus size={15} aria-hidden="true" /> 新建知识库
          </Button>}
        </div>
        {(error || actionError) && <div role="alert" className="flex items-center gap-2 rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700">
          {error || actionError}{error && <Button type="button" size="sm" variant="secondary" onClick={refresh}>重试</Button>}
        </div>}
        {notice && <p role="status" className="text-xs text-brand-700">{notice}</p>}
      </header>
      <div className="min-h-0 flex-1 overflow-auto bg-steel-50/60 px-4 py-4 sm:px-5">
        {!page ? !error && <div className="grid min-h-32 place-items-center"><Spinner className="h-5 w-5" label="加载知识库" /></div> : <>
          {page.items.length ? <ul className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
            {page.items.map(item => {
              const publication = 'installed_id' in item ? item : null;
              const personal = 'installed_from' in item ? item : null;
              const builtin = 'collection' in item;
              const source = publication ? `${publication.author} 发布` : personal?.installed_from ? '市场安装' : '私有';
              const metadata = builtin ? 'Milvus 集合' :
                `${source} · ${item.document_count} 个文件${personal ? ` · ${personal.ready_count} 个已索引` : ''}`;
              return <ResourceCard key={item.id} icon={BookOpen} title={item.title} description={item.description}
                metadata={metadata}>
                <Button type="button" size="sm" variant="ghost" disabled={!!installing} aria-label={`查看知识库 ${item.title}`}
                  onClick={() => open(item, builtin ? 'builtin' : publication ? 'market' : 'mine')}><Info size={14} aria-hidden="true" /> 详情</Button>
                {personal && !personal.installed_from && <Button type="button" size="sm" variant="ghost" className="ml-auto"
                  onClick={() => setDrawer({ type: 'publication', base: personal })}>
                  <Upload size={14} aria-hidden="true" /> {personal.publication_id ? '管理发布' : '发布'}
                </Button>}
                {publication && <Button type="button" size="sm" variant="subtle" className="ml-auto"
                  disabled={!!installing} loading={installing === item.id} onClick={() => void install(publication)}>
                  {publication.installed_id ? '打开我的知识' : <><Download size={14} aria-hidden="true" /> 安装</>}
                </Button>}
              </ResourceCard>;
            })}
          </ul> : <p className="rounded-xl border border-dashed border-steel-200 bg-white px-4 py-8 text-center text-sm text-steel-600">
            {query.trim() ? '没有找到符合条件的知识库。' : emptyText[scope]}
          </p>}
          <KnowledgePagination offset={offset} hasMore={page.has_more} onChange={setOffset} />
        </>}
      </div>
    </div>
    {drawer?.type === 'detail' && <KnowledgeDetailDrawer key={`${drawer.scope}:${drawer.id}`} {...drawer} onClose={closeDetail}
      onEdit={base => setDrawer({ type: 'settings', base })}
      onPublish={base => setDrawer({ type: 'publication', base, fromDetail: true })} onInstalled={openInstalled}
      onDeleted={() => { closeDetail(); setNotice('知识库已从我的知识移除。'); }} />}
    {drawer?.type === 'settings' && <KnowledgeSettingsDrawer base={drawer.base}
      onClose={() => drawer.base ? open(drawer.base, 'mine') : setDrawer(null)}
      onSaved={base => { select('mine'); open(base, 'mine'); refresh(); }} />}
    {drawer?.type === 'publication' && <KnowledgePublicationDrawer base={drawer.base}
      onClose={() => drawer.fromDetail ? open(drawer.base, 'mine') : setDrawer(null)}
      onSaved={enabled => {
        if (drawer.fromDetail) open(drawer.base, 'mine');
        else setDrawer(null);
        setNotice(enabled ? '知识库已发布到知识市场。' : '知识库已从知识市场下架。');
        refresh();
      }} />}
  </section>;
}
