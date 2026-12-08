import { useEffect, useRef, useState } from 'react';
import { BookOpen, Check, Download, Info, Library, Pencil, Plus, Search, Store, Trash2, Upload } from 'lucide-react';
import { Button } from '@/components/ui/Button';
import { IconButton } from '@/components/ui/IconButton';
import { Spinner } from '@/components/ui/Spinner';
import {
  errorMessage, installBuiltinSkill, installMarketSkill, listAccountSkills, listExpertSkills, listMarketSkills, publishSkill, removeSkill,
  type WorkspaceAccountSkill, type WorkspaceMarketSkill, type WorkspaceSkill, type WorkspaceSkillLocation,
} from './api';
import { ResourceCard } from './WorkspaceCatalogPanel';
import { WorkspaceResourceDrawer } from './WorkspaceResourceDrawer';
import { WorkspaceSkillDetail } from './WorkspaceSkillDetail';
import { WorkspaceSkillEditor } from './WorkspaceSkillEditor';
import { WorkspaceSkillImportDialog } from './WorkspaceSkillImportDialog';

const tabs = [
  { id: 'mine', label: '我的技能', icon: Library },
  { id: 'builtin', label: '内置技能', icon: BookOpen },
  { id: 'market', label: '技能市场', icon: Store },
] as const;
type Tab = typeof tabs[number]['id'];
type SkillItem = WorkspaceSkill | WorkspaceAccountSkill | WorkspaceMarketSkill;
type SkillPage = { items: SkillItem[]; has_more?: boolean; builtinCopies?: Map<string, string> };
const PAGE_SIZE = 24;

function locationOf(skill: SkillItem): WorkspaceSkillLocation {
  if ('package_id' in skill) return { scope: 'mine', id: skill.package_id };
  if ('publication_id' in skill) return { scope: 'market', id: skill.publication_id };
  return { scope: 'builtin', id: skill.id };
}

export function WorkspaceSkillsPanel() {
  const [tab, setTab] = useState<Tab>('mine');
  const [query, setQuery] = useState('');
  const [offset, setOffset] = useState(0);
  const [revision, setRevision] = useState(0);
  const [page, setPage] = useState<SkillPage | null>(null);
  const [loadError, setLoadError] = useState('');
  const [actionError, setActionError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const [detail, setDetail] = useState<SkillItem | null>(null);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [editing, setEditing] = useState<WorkspaceAccountSkill | null>(null);
  const [recentId, setRecentId] = useState('');
  const cards = useRef<HTMLDivElement>(null);
  const [dialog, setDialog] = useState<{ action: 'publish' | 'delete'; skill: WorkspaceAccountSkill } | null>(null);
  const needle = query.trim().toLowerCase();
  const marketQuery = tab === 'market' ? needle : '';

  useEffect(() => {
    const controller = new AbortController();
    setPage(null);
    setLoadError('');
    const load = async () => {
      try {
        let result: SkillPage;
        if (tab === 'builtin') {
          const [items, personal] = await Promise.all([listExpertSkills(controller.signal), listAccountSkills(controller.signal)]);
          const builtinCopies = new Map<string, string>();
          for (const skill of personal) {
            if (skill.builtin_id) builtinCopies.set(skill.builtin_id, skill.package_id);
          }
          result = { items, builtinCopies };
        } else {
          result = tab === 'market' ? await listMarketSkills(marketQuery, offset, controller.signal)
            : { items: await listAccountSkills(controller.signal) };
        }
        if (!controller.signal.aborted) setPage(result);
      } catch (error) {
        if (!controller.signal.aborted) setLoadError(errorMessage(error));
      }
    };
    const timer = window.setTimeout(() => void load(), marketQuery ? 200 : 0);
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [tab, marketQuery, offset, revision]);

  useEffect(() => {
    if (tab === 'mine' && recentId && page) cards.current?.querySelector('[data-highlighted="true"]')?.scrollIntoView({ block: 'nearest' });
  }, [tab, recentId, page]);

  const refresh = () => setRevision(value => value + 1);
  const selectTab = (value: Tab) => {
    if (value === tab) return;
    setPage(null);
    setTab(value);
    setQuery('');
    setOffset(0);
    setNotice('');
    setActionError('');
  };

  const change = async (operation: () => Promise<unknown>, message: string) => {
    setBusy(true);
    setActionError('');
    setNotice('');
    try {
      await operation();
      setDialog(null);
      setNotice(message);
      refresh();
    } catch (error) {
      setActionError(errorMessage(error));
    } finally {
      setBusy(false);
    }
  };

  const showPersonalSkill = (id: string) => {
    selectTab('mine');
    setDetail(null);
    setRecentId(id);
  };

  const builtinAction = (skill: WorkspaceSkill) => {
    const installed = page?.builtinCopies?.get(skill.id);
    const label = installed ? '查看我的技能' : '创建到我的技能';
    const Icon = installed ? Check : Plus;
    return <Button type="button" size="sm" variant="subtle" className="ml-auto" disabled={busy} aria-label={`${label} ${skill.title}`}
      onClick={() => installed ? showPersonalSkill(installed) : void change(async () => {
        const copy = await installBuiltinSkill(skill.id);
        showPersonalSkill(copy.package_id);
      }, '已创建到「我的技能」。')}>
      <Icon size={14} aria-hidden="true" /> {label}
    </Button>;
  };

  const visible = page?.items.filter(skill => tab === 'market' ||
    [skill.title, skill.id, skill.description].some(value => value.toLowerCase().includes(needle))) ?? [];
  const actionAlert = actionError && <p role="alert" className="rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700">{actionError}</p>;

  return <section aria-label="技能库" className="flex min-h-0 flex-1 flex-col gap-3">
    <nav aria-label="技能视图" className="surface flex shrink-0 gap-1 overflow-x-auto px-2 sm:gap-3 sm:px-4">
      {tabs.map(({ id, label, icon: Icon }) => <button key={id} type="button" aria-pressed={tab === id} onClick={() => selectTab(id)}
        className="inline-flex shrink-0 items-center gap-1.5 border-b-2 border-transparent px-2 py-3 text-xs font-medium text-steel-600 hover:text-brand-700 focus-visible:outline-brand-500 aria-pressed:border-brand-600 aria-pressed:text-brand-700 sm:px-3 sm:text-sm">
        <Icon size={16} aria-hidden="true" />{label}
      </button>)}
    </nav>
    <div className="surface flex min-h-0 flex-1 flex-col overflow-hidden">
      <header className="shrink-0 space-y-2 border-b border-steel-100 px-4 py-3 sm:px-5">
        <div className="flex flex-wrap items-center gap-2">
          <p className="mr-auto text-xs leading-5 text-steel-600">{tab === 'mine' ? '编辑个人技能，或在专家的技能列表中添加。'
            : tab === 'builtin' ? '查看平台内置技能，按需创建个人副本。' : '安装发布的技能包，并在「我的技能」中管理。'}</p>
          <label className="flex h-8 min-w-[150px] flex-1 items-center gap-2 rounded-lg border border-steel-200 bg-white px-2.5 text-steel-500 focus-within:border-brand-500 sm:max-w-xs">
            <Search size={14} aria-hidden="true" />
            <input aria-label="搜索技能" placeholder="搜索名称或用途" value={query} onChange={event => { setQuery(event.target.value); setOffset(0); }}
              className="w-full min-w-0 bg-transparent text-xs text-steel-800 outline-none" />
          </label>
          {tab === 'mine' && <Button size="sm" disabled={busy} onClick={() => setUploadOpen(true)}><Upload size={14} aria-hidden="true" /> 导入技能</Button>}
        </div>
        {loadError && <div role="alert" className="flex flex-wrap items-center gap-2 rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700">
          {loadError}<Button variant="secondary" size="sm" onClick={refresh}>重试</Button>
        </div>}
        {!dialog && !detail && actionAlert}
        {notice && <p role="status" className="text-xs text-brand-700">{notice}</p>}
      </header>
      <div ref={cards} className="min-h-0 flex-1 overflow-auto bg-steel-50/60 px-4 py-4 sm:px-5">
        {!page ? !loadError && <div className="grid min-h-32 place-items-center"><Spinner className="h-5 w-5" label="加载技能" /></div>
          : <>
            {visible.length > 0 ? <ul className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
              {visible.map(skill => {
                const location = locationOf(skill);
                const source = 'publisher' in skill ? skill.publisher : 'package_id' in skill
                  ? (skill.builtin_id ? '来自内置技能' : skill.source_id ? '市场安装' : '自定义') : skill.source === 'octop' ? 'Octop' : '平台内置';
                return <ResourceCard key={location.id} icon={BookOpen} title={skill.title} metadata={`${skill.id} · ${source}`}
                  description={skill.description} reference={skill.availability === 'reference'}
                  highlighted={location.scope === 'mine' && location.id === recentId}>
                  <Button type="button" size="sm" variant="ghost" disabled={busy} aria-label={`查看技能 ${skill.title}`}
                    onClick={() => { setActionError(''); setDetail(skill); }}>
                    <Info size={14} aria-hidden="true" /> 详情
                  </Button>
                  {'package_id' in skill && <div className="ml-auto flex flex-wrap items-center gap-1">
                    <Button type="button" size="sm" variant="ghost" disabled={busy} onClick={() => setEditing(skill)}>
                      <Pencil size={14} aria-hidden="true" /> 编辑
                    </Button>
                    <Button type="button" size="sm" variant="ghost" disabled={busy} onClick={() => { setActionError(''); setDialog({ action: 'publish', skill }); }}>
                      <Upload size={14} aria-hidden="true" /> {skill.publication_id ? '管理发布' : '发布'}
                    </Button>
                    <IconButton type="button" title={`删除技能 ${skill.title}`} disabled={busy} onClick={() => { setActionError(''); setDialog({ action: 'delete', skill }); }}>
                      <Trash2 size={14} className="text-rose-700" aria-hidden="true" />
                    </IconButton>
                  </div>}
                  {'installed' in skill && <Button size="sm" variant="subtle" className="ml-auto" disabled={busy}
                    onClick={() => skill.installed ? selectTab('mine') : void change(() => installMarketSkill(skill.publication_id), '已安装到「我的技能」。')}>
                    {skill.installed ? '查看我的技能' : <><Download size={14} aria-hidden="true" /> 安装</>}
                  </Button>}
                  {location.scope === 'builtin' && builtinAction(skill)}
                </ResourceCard>;
              })}
            </ul> : <p className="rounded-xl border border-dashed border-steel-200 bg-white px-4 py-8 text-center text-sm text-steel-600">
              {needle ? '没有找到符合条件的技能。' : tab === 'mine' ? '还没有个人技能。可以从内置技能创建，也可以导入技能包。' : '暂无技能。'}
            </p>}
            {tab === 'market' && (offset > 0 || page.has_more) && <div className="mt-3 flex justify-center gap-2">
              <Button size="sm" variant="secondary" disabled={offset === 0} onClick={() => setOffset(value => value - PAGE_SIZE)}>上一页</Button>
              <Button size="sm" variant="secondary" disabled={!page.has_more} onClick={() => setOffset(value => value + PAGE_SIZE)}>下一页</Button>
            </div>}
          </>}
      </div>
    </div>
    {detail && <WorkspaceSkillDetail location={locationOf(detail)} skill={detail} busy={busy} actionError={actionError}
      action={locationOf(detail).scope === 'builtin' ? builtinAction(detail) : undefined}
      onClose={() => { setDetail(null); setActionError(''); }} />}
    {uploadOpen && <WorkspaceSkillImportDialog onClose={() => setUploadOpen(false)}
      onImported={() => { setNotice('技能包已导入。'); setUploadOpen(false); setQuery(''); refresh(); }} />}
    {editing && <WorkspaceSkillEditor key={editing.package_id} skill={editing} onClose={() => setEditing(null)}
      onSaved={({ skill }) => { setEditing(skill); refresh(); }} />}
    {dialog && <WorkspaceResourceDrawer title={dialog.action === 'delete' ? '删除技能' : dialog.skill.publication_id ? '管理发布' : '发布到技能市场'}
      subtitle={dialog.skill.title} busy={busy} onClose={() => { setDialog(null); setActionError(''); }} footer={<>
        {dialog.action === 'publish' && dialog.skill.publication_id && <Button size="sm" variant="ghost" className="mr-auto text-rose-700" disabled={busy}
          onClick={() => void change(() => publishSkill(dialog.skill.package_id, false), '技能已下架。')}>下架技能</Button>}
        <Button size="sm" variant="secondary" disabled={busy} onClick={() => { setDialog(null); setActionError(''); }}>取消</Button>
        {dialog.action === 'delete' ? <Button size="sm" variant="danger" loading={busy}
          onClick={() => void change(() => removeSkill(dialog.skill.package_id), '技能已删除。')}>确认删除</Button>
          : <Button size="sm" loading={busy} onClick={() => void change(() => publishSkill(dialog.skill.package_id, true), '技能已发布。')}>
            {dialog.skill.publication_id ? '更新发布' : '发布技能'}
          </Button>}
      </>}>
      <p className="text-sm leading-6 text-steel-700">{dialog.action === 'delete'
        ? '删除后，此技能会从你的专家配置中移除。已发布的技能也会下架。'
        : '发布后，平台用户可以查看和安装此技能的完整包，包括说明和配套文件。再次发布会更新市场中的版本。'}</p>
      {actionAlert}
    </WorkspaceResourceDrawer>}
  </section>;
}
