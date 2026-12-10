import { useEffect, useId, useLayoutEffect, useRef, useState, type KeyboardEvent, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import {
  BarChart3, BookOpen, Bot, Check, Code2, FileText, GraduationCap, Library, MessageSquare, MoreHorizontal, Pencil, Plus,
  RefreshCw, Search, ShieldCheck, Sparkles, Store, Terminal, Upload, UsersRound, Wrench, type LucideIcon,
} from 'lucide-react';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { IconButton } from '@/components/ui/IconButton';
import { Spinner } from '@/components/ui/Spinner';
import {
  archiveExpertProfile, errorMessage, installExpertTemplate, listExpertMarket, listExpertProfiles, listExpertTemplates,
  readExpertProfile, saveExpertProfile, setExpertPublication, updateExpertSettings, type ExpertTemplateKind,
  type WorkspaceExpertInstall, type WorkspaceExpertMarket, type WorkspaceExpertProfile,
  type WorkspaceExpertProfileDefinition, type WorkspaceExpertSettings, type WorkspaceExpertTemplate,
} from './api';
import { WorkspaceCatalogPanel } from './WorkspaceCatalogPanel';
import { WorkspaceExpertEditor } from './WorkspaceExpertEditor';
import { EXPERT_SETTINGS_LABELS, WorkspaceExpertManageDrawer, type ExpertSettingsSection } from './WorkspaceExpertManageDrawer';
import { WorkspaceExpertTemplateDrawer } from './WorkspaceExpertTemplateDrawer';
import { WorkspaceResourceDrawer } from './WorkspaceResourceDrawer';

const TABS = [
  { id: 'mine', label: '我的专家', icon: GraduationCap },
  { id: 'team', label: '我的团队', icon: UsersRound },
  { id: 'builtin', label: '内置专家', icon: BookOpen },
  { id: 'market', label: '专家市场', icon: Store },
] as const;
type Tab = typeof TABS[number]['id'];
const isDefaultExpert = (profile: WorkspaceExpertProfile) =>
  profile.template_kind === 'builtin' && profile.template_id === 'general-assistant';
const AVATARS: Record<string, [LucideIcon, string]> = {
  'general-assistant': [Bot, 'bg-amber-50 text-amber-700'],
  'ai-coding-coach': [Code2, 'bg-sky-50 text-sky-700'],
  'ai-safety-guardian': [ShieldCheck, 'bg-orange-50 text-orange-700'],
  'business-operations': [UsersRound, 'bg-teal-50 text-teal-700'],
  'clinical-learning-subscription': [GraduationCap, 'bg-emerald-50 text-emerald-700'],
  'ops-engineer': [Terminal, 'bg-slate-100 text-slate-700'],
  'data-analyst': [BarChart3, 'bg-sky-50 text-sky-700'],
  'report-editor': [FileText, 'bg-violet-50 text-violet-700'],
  'quality-reviewer': [ShieldCheck, 'bg-emerald-50 text-emerald-700'],
  'automation-engineer': [Code2, 'bg-teal-50 text-teal-700'],
};

export function WorkspaceExpertsPanel({ spaceId, active = false, revision = 0, onChat }: {
  spaceId?: string;
  active?: boolean;
  revision?: number;
  onChat: (expertId: string) => Promise<void>;
}) {
  const [tab, setTab] = useState<Tab>('mine');
  const [profiles, setProfiles] = useState<WorkspaceExpertProfile[] | null>(null);
  const [templates, setTemplates] = useState<WorkspaceExpertTemplate[]>([]);
  const [market, setMarket] = useState<WorkspaceExpertMarket>({ items: [], has_more: false });
  const [query, setQuery] = useState('');
  const [offset, setOffset] = useState(0);
  const [attempt, setAttempt] = useState(0);
  const [loading, setLoading] = useState(true);
  const [loadingMarket, setLoadingMarket] = useState(false);
  const [loadError, setLoadError] = useState('');
  const [marketError, setMarketError] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [recentId, setRecentId] = useState('');
  const [editor, setEditor] = useState<WorkspaceExpertProfile | 'new' | null>(null);
  const [preview, setPreview] = useState<{ kind: ExpertTemplateKind; template: WorkspaceExpertTemplate } | null>(null);
  const [publication, setPublication] = useState<WorkspaceExpertProfile | null>(null);
  const [management, setManagement] = useState<{ profile: WorkspaceExpertProfile; section: ExpertSettingsSection } | null>(null);
  const mutation = useRef(false);
  const editorExpert = editor && editor !== 'new' ? editor : undefined;
  const modalOpen = Boolean(editor || preview || publication || management);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setLoadError('');
    void Promise.all([listExpertProfiles(controller.signal), listExpertTemplates(controller.signal)]).then(([mine, builtins]) => {
      if (!controller.signal.aborted) {
        setProfiles(mine);
        setTemplates(builtins);
      }
    }).catch(err => {
      if (!controller.signal.aborted) setLoadError(errorMessage(err));
    }).finally(() => {
      if (!controller.signal.aborted) setLoading(false);
    });
    return () => controller.abort();
  }, [attempt]);

  useEffect(() => {
    if (tab !== 'market') return;
    const controller = new AbortController();
    setLoadingMarket(true);
    setMarketError('');
    const timer = window.setTimeout(() => {
      void listExpertMarket(query, offset, controller.signal).then(result => {
        if (controller.signal.aborted) return;
        setMarket(current => offset ? { ...result, items: [...current.items, ...result.items] } : result);
      }).catch(err => {
        if (!controller.signal.aborted) setMarketError(errorMessage(err));
      }).finally(() => {
        if (!controller.signal.aborted) setLoadingMarket(false);
      });
    }, offset ? 0 : 160);
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [tab, query, offset, attempt]);

  const selectTab = (value: Tab) => {
    setTab(value);
    setQuery('');
    setOffset(0);
    setError('');
    setNotice('');
  };

  const perform = async (action: () => Promise<void>) => {
    if (mutation.current) return;
    mutation.current = true;
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await action();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      mutation.current = false;
      setBusy(false);
    }
  };

  const upsert = (profile: WorkspaceExpertProfile) => setProfiles(current => {
    const list = current ?? [];
    return list.some(item => item.id === profile.id)
      ? list.map(item => item.id === profile.id ? profile : item) : [profile, ...list];
  });

  const showProfile = (profile: WorkspaceExpertProfile) => {
    selectTab('mine');
    setRecentId(profile.id);
  };

  const findInstalled = (kind: ExpertTemplateKind, id: string) => profiles?.find(profile =>
    (profile.template_kind === kind && profile.template_id === id) || (kind === 'market' && profile.publication_id === id),
  );

  const edit = (value: WorkspaceExpertProfile | 'new') => {
    setError('');
    if (value === 'new') setEditor(value);
    else void perform(async () => setEditor(await readExpertProfile(value.id)));
  };

  const save = (values: WorkspaceExpertProfileDefinition) => perform(async () => {
    const profile = await saveExpertProfile(values, editorExpert?.id);
    upsert(profile);
    setEditor(null);
    showProfile(profile);
    setNotice(editorExpert ? '专家已更新。' : `已创建「${profile.title}」。`);
  });

  const manage = (profile: WorkspaceExpertProfile, section: ExpertSettingsSection) => perform(async () => {
    setManagement({ profile: await readExpertProfile(profile.id), section });
  });

  const saveSettings = (settings: WorkspaceExpertSettings) => perform(async () => {
    if (!management) return;
    upsert(await updateExpertSettings(management.profile.id, settings));
    setNotice(`${EXPERT_SETTINGS_LABELS[management.section]}设置已保存。`);
    setManagement(null);
  });

  const install = (kind: ExpertTemplateKind, id: string, values?: WorkspaceExpertInstall) => perform(async () => {
    const profile = await installExpertTemplate(kind, id, values);
    upsert(profile);
    setPreview(null);
    showProfile(profile);
    setNotice(`已创建「${profile.title}」，可以开始对话。`);
  });

  const publish = (profile: WorkspaceExpertProfile, enabled: boolean) => perform(async () => {
    upsert(await setExpertPublication(profile.id, enabled));
    setPublication(null);
    setNotice(enabled ? '模板已发布到专家市场。' : '模板已从专家市场下架。');
  });

  const archive = (profile: WorkspaceExpertProfile) => perform(async () => {
    await archiveExpertProfile(profile.id);
    setProfiles(current => current?.filter(item => item.id !== profile.id) ?? []);
    setEditor(null);
    setNotice(`已移除「${profile.title}」。`);
  });

  const matches = (item: { title: string; description: string }) =>
    `${item.title} ${item.description}`.toLowerCase().includes(query.trim().toLowerCase());
  const visibleProfiles = profiles?.filter(matches) ?? [];
  const visibleTemplates = tab === 'builtin' ? templates.filter(matches) : market.items;
  const isMine = tab === 'mine';
  const errorText = loadError || (tab === 'market' ? marketError : '') || (!modalOpen ? error : '');
  const refresh = () => { setOffset(0); setAttempt(value => value + 1); };
  const count = isMine ? visibleProfiles.length : visibleTemplates.length;

  return (
    <section aria-label="专家中心" className="flex min-h-0 flex-1 flex-col gap-3">
      <nav aria-label="专家视图" className="surface flex shrink-0 gap-1 overflow-x-auto px-2 sm:gap-3 sm:px-4">
        {TABS.filter(item => item.id !== 'team' || spaceId).map(({ id, label, icon: Icon }) => <button key={id} type="button" aria-pressed={tab === id}
          onClick={() => selectTab(id)}
          className="inline-flex shrink-0 items-center gap-1.5 border-b-2 border-transparent px-2 py-3 text-xs font-medium text-steel-600 hover:text-brand-700 focus-visible:outline-brand-500 aria-pressed:border-brand-600 aria-pressed:text-brand-700 sm:px-3 sm:text-sm">
          <Icon size={16} aria-hidden="true" />{label}
        </button>)}
      </nav>
      {tab === 'team' ? spaceId ? <WorkspaceCatalogPanel spaceId={spaceId} active={active} revision={revision} /> : (
        <div className="surface grid flex-1 place-items-center p-5 text-center">
          <p className="text-sm text-steel-600">从「历史工作」打开协作空间，即可管理参与分工的专家。</p>
        </div>
      ) : (
        <div className="surface flex min-h-0 flex-1 flex-col overflow-hidden">
          <header className="shrink-0 space-y-2 border-b border-steel-100 px-4 py-3 sm:px-5">
            <div className="flex flex-wrap items-center gap-2">
              <div className="mr-auto min-w-0">
                {(profiles && !loading && (tab !== 'market' || !loadingMarket)) &&
                  <span className="text-xs text-steel-500">{tab === 'market' && market.has_more ? '已加载' : '共 '}{count} 位专家</span>}
              </div>
              <label className="flex h-8 min-w-[140px] flex-1 items-center gap-2 rounded-lg border border-steel-200 bg-white px-2.5 text-steel-500 focus-within:border-brand-500 sm:max-w-xs">
                <Search size={14} aria-hidden="true" />
                <input type="search" value={query} maxLength={200} aria-label="搜索专家" placeholder="搜索名称或专长"
                  onChange={event => { setQuery(event.target.value); setOffset(0); }}
                  className="w-full min-w-0 bg-transparent text-xs text-steel-800 outline-none" />
              </label>
              <IconButton type="button" title="刷新专家列表" disabled={loading || loadingMarket || busy} onClick={refresh}>
                <RefreshCw size={15} aria-hidden="true" />
              </IconButton>
              {isMine && <Button type="button" size="sm" disabled={!profiles || busy} onClick={() => edit('new')}>
                <Plus size={15} aria-hidden="true" /> 新建专家
              </Button>}
            </div>
            {errorText && <div role="alert" className="flex flex-wrap items-center gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
              {errorText}
              {(loadError || marketError) && <Button size="sm" variant="secondary" onClick={refresh}>重试</Button>}
            </div>}
            {notice && <p role="status" className="text-xs text-brand-700">{notice}</p>}
          </header>
          <div className="min-h-0 flex-1 overflow-auto bg-steel-50/60 px-4 py-4 sm:px-5">
            {loading || (tab === 'market' && loadingMarket && !offset) ? (
              <div className="grid min-h-32 place-items-center"><Spinner className="h-5 w-5" label="加载专家" /></div>
            ) : !count ? (
              !errorText && <div className="grid min-h-44 justify-items-center content-center gap-3 rounded-xl border border-dashed border-steel-200 bg-white p-5 text-center text-sm text-steel-600">
                <p>{query.trim() ? '没有符合搜索条件的专家。' : isMine ? '从模板创建专家，或新建自己的专家。' : '市场暂时没有发布的专家模板。'}</p>
                {isMine && !query.trim() && <Button size="sm" variant="secondary" onClick={() => selectTab('builtin')}>
                  <BookOpen size={15} aria-hidden="true" /> 浏览内置专家
                </Button>}
              </div>
            ) : (
              <ul className="grid gap-3 md:grid-cols-2 min-[1600px]:grid-cols-3">
                {isMine ? visibleProfiles.map(profile => <ExpertCard key={profile.id} title={profile.title}
                  description={profile.description} avatar={profile.template_id ?? profile.id} highlighted={recentId === profile.id}
                  source={profile.template_kind === 'market' ? '市场模板' : profile.template_id ? '来自内置模板' : '自定义'}
                  badge={isDefaultExpert(profile) ? '默认' : profile.publication_id ? '已发布' : undefined}>
                  <Button type="button" size="sm" variant="subtle" disabled={busy} aria-label={`与 ${profile.title} 对话`}
                    onClick={() => void perform(() => onChat(profile.id))}><MessageSquare size={14} aria-hidden="true" /> 对话</Button>
                  <Button type="button" size="sm" variant="ghost" disabled={busy} aria-label={`编辑专家 ${profile.title}`}
                    onClick={() => edit(profile)}><Pencil size={14} aria-hidden="true" /> 编辑</Button>
                  <Button type="button" size="sm" variant="ghost" className="ml-auto" disabled={busy}
                    aria-label={`发布专家 ${profile.title}`} onClick={() => { setError(''); setPublication(profile); }}>
                    <Upload size={14} aria-hidden="true" /> {profile.publication_id ? '管理发布' : '发布'}
                  </Button>
                  <ExpertActions title={profile.title} disabled={busy} onSelect={section => void manage(profile, section)} />
                </ExpertCard>) : visibleTemplates.map(template => {
                  const kind = tab === 'builtin' ? 'builtin' : 'market';
                  const installed = findInstalled(kind, template.id);
                  const view = () => { setError(''); setPreview({ kind, template }); };
                  const createLabel = kind === 'builtin' ? '创建到我的专家' : '从模板创建';
                  const create = kind === 'builtin' ? () => void install(kind, template.id) : view;
                  return <ExpertCard key={template.id} title={template.title} description={template.description} avatar={template.id}
                    source={template.publisher ?? (template.source === 'octop' ? 'Octop' : '平台内置')}
                    badge={installed ? '已创建' : undefined}>
                    <Button type="button" size="sm" variant="subtle" disabled={busy}
                      aria-label={`${installed ? '查看已创建专家' : createLabel} ${template.title}`}
                      onClick={installed ? () => showProfile(installed) : create}>
                      {installed ? <Check size={14} aria-hidden="true" /> : <Plus size={14} aria-hidden="true" />}
                      {installed ? '查看我的专家' : createLabel}
                    </Button>
                    <Button type="button" size="sm" variant="ghost" disabled={busy}
                      aria-label={`查看模板 ${template.title}`} onClick={view}>详情</Button>
                  </ExpertCard>;
                })}
              </ul>
            )}
            {tab === 'market' && market.has_more && count > 0 && <div className="mt-4 flex justify-center">
              <Button size="sm" variant="secondary" loading={loadingMarket} onClick={() => setOffset(market.items.length)}>加载更多</Button>
            </div>}
          </div>
        </div>
      )}
      {editor && <WorkspaceExpertEditor expert={editorExpert} profile busy={busy} error={error}
        onClose={() => { setError(''); setEditor(null); }} onSave={values => void save(values)}
        onRemove={editorExpert && !isDefaultExpert(editorExpert) ? () => void archive(editorExpert) : undefined} />}
      {preview && <WorkspaceExpertTemplateDrawer template={preview.template} kind={preview.kind} busy={busy} error={error}
        installed={!!findInstalled(preview.kind, preview.template.id)} onClose={() => { setError(''); setPreview(null); }}
        onInstall={values => void install(preview.kind, preview.template.id, values)} />}
      {management && <WorkspaceExpertManageDrawer profile={management.profile} section={management.section}
        busy={busy} error={error}
        onClose={() => { setError(''); setManagement(null); }} onSave={settings => void saveSettings(settings)} />}
      {publication && <WorkspaceResourceDrawer title={publication.publication_id ? '管理发布' : '发布到专家市场'}
        subtitle={publication.title} busy={busy} onClose={() => { setError(''); setPublication(null); }} footer={<>
          {publication.publication_id && <Button variant="ghost" size="sm" className="mr-auto text-rose-700" disabled={busy}
            onClick={() => void publish(publication, false)}>下架模板</Button>}
          <Button variant="secondary" size="sm" disabled={busy} onClick={() => { setError(''); setPublication(null); }}>取消</Button>
          <Button size="sm" loading={busy} onClick={() => void publish(publication, true)}>
            {publication.publication_id ? '更新发布' : '发布模板'}
          </Button>
        </>}>
        <p className="text-sm leading-6 text-steel-700">发布后，平台账号可以查看并复制这位专家的提示词、技能及配套文件、子智能体配置。再次发布会更新市场中的模板。知识库可在创建专家后单独配置。</p>
        <div className="mt-4 rounded-xl border border-steel-200 bg-steel-50 px-3 py-3 text-xs leading-5 text-steel-700">{publication.description}</div>
        {error && <p role="alert" className="mt-3 text-xs text-rose-700">{error}</p>}
      </WorkspaceResourceDrawer>}
    </section>
  );
}

const EXPERT_ACTIONS = [
  { section: 'skills', icon: Sparkles },
  { section: 'subagents', icon: Bot },
  { section: 'knowledge', icon: Library },
  { section: 'tools', icon: Wrench },
] as const;

function ExpertActions({ title, disabled, onSelect }: {
  title: string;
  disabled: boolean;
  onSelect: (section: ExpertSettingsSection) => void;
}) {
  const [open, setOpen] = useState(false);
  const menuId = useId();
  const trigger = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);

  useLayoutEffect(() => {
    const button = trigger.current;
    const popup = menu.current;
    if (!open || !button || !popup) return;

    const margin = 8;
    const gap = 4;
    const anchor = button.getBoundingClientRect();
    const bounds = popup.getBoundingClientRect();
    const above = anchor.top - gap - margin;
    const below = window.innerHeight - anchor.bottom - gap - margin;
    const opensDown = bounds.height <= below || below >= above;
    const height = Math.min(bounds.height, Math.max(0, opensDown ? below : above));
    const left = Math.max(margin, Math.min(anchor.right - bounds.width, document.documentElement.clientWidth - bounds.width - margin));
    popup.style.left = `${left}px`;
    popup.style.top = `${opensDown ? anchor.bottom + gap : anchor.top - gap - height}px`;
    popup.style.maxHeight = `${height}px`;
    popup.querySelector('button')?.focus({ preventScroll: true });

    const closeOutside = (event: PointerEvent) => {
      if (event.target instanceof Node && !button.contains(event.target) && !popup.contains(event.target)) setOpen(false);
    };
    const closeOnMove = (event: Event) => {
      if (event.type === 'scroll') {
        const current = button.getBoundingClientRect();
        if (current.left === anchor.left && current.top === anchor.top) return;
      }
      if (popup.contains(document.activeElement)) button.focus({ preventScroll: true });
      setOpen(false);
    };
    document.addEventListener('pointerdown', closeOutside);
    window.addEventListener('scroll', closeOnMove, true);
    window.addEventListener('resize', closeOnMove);
    return () => {
      document.removeEventListener('pointerdown', closeOutside);
      window.removeEventListener('scroll', closeOnMove, true);
      window.removeEventListener('resize', closeOnMove);
    };
  }, [open]);

  const handleKeys = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === 'Escape' && open) {
      event.preventDefault();
      setOpen(false);
      trigger.current?.focus({ preventScroll: true });
    } else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      if (!open) {
        setOpen(true);
        return;
      }
      const items = Array.from(menu.current?.querySelectorAll('button') ?? []);
      const current = items.indexOf(document.activeElement as HTMLButtonElement);
      const direction = event.key === 'ArrowDown' ? 1 : -1;
      items[(current + direction + items.length) % items.length]?.focus();
    }
  };

  return <div className="shrink-0" onKeyDown={handleKeys}
    onBlur={event => {
      if (!event.currentTarget.contains(event.relatedTarget) && !menu.current?.contains(event.relatedTarget)) setOpen(false);
    }}>
    <IconButton ref={trigger} type="button" className="h-8 w-8" title="更多管理" aria-label={`更多操作 ${title}`}
      aria-haspopup="menu" aria-expanded={open} aria-controls={open ? menuId : undefined}
      active={open} disabled={disabled} onClick={() => setOpen(value => !value)}>
      <MoreHorizontal size={17} aria-hidden="true" />
    </IconButton>
    {open && createPortal(<div id={menuId} role="menu" aria-label={`${title}的管理入口`} ref={menu}
      className="fixed z-[60] w-36 max-w-[calc(100vw_-_1rem)] overflow-y-auto overscroll-contain rounded-xl border border-steel-200 bg-white p-1 shadow-lg">
      {EXPERT_ACTIONS.map(({ section, icon: Icon }) => <button key={section} type="button" role="menuitem"
        className="flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-left text-sm text-steel-700 hover:bg-brand-50 hover:text-brand-700 focus-visible:bg-brand-50 focus-visible:outline-none"
        onClick={() => { trigger.current?.focus({ preventScroll: true }); setOpen(false); onSelect(section); }}>
        <Icon size={16} aria-hidden="true" /> {EXPERT_SETTINGS_LABELS[section]}
      </button>)}
    </div>, document.body)}
  </div>;
}

function ExpertCard({ title, description, avatar, source, badge, highlighted, children }: {
  title: string;
  description: string;
  avatar: string;
  source: string;
  badge?: string;
  highlighted?: boolean;
  children: ReactNode;
}) {
  const [Icon, colors] = AVATARS[avatar] ?? [Bot, 'bg-brand-50 text-brand-700'];
  return <li className={`flex min-w-0 flex-col rounded-xl border bg-white transition-colors hover:border-brand-300 ${highlighted ? 'border-brand-300 ring-2 ring-brand-100' : 'border-steel-200'}`}>
    <div className="flex flex-1 flex-col gap-2 p-3.5 sm:p-4">
      <div className="flex items-start gap-3">
        <span className={`grid h-10 w-10 shrink-0 place-items-center rounded-xl ${colors}`}><Icon size={20} aria-hidden="true" /></span>
        <div className="min-w-0 flex-1">
          <h3 className="break-words text-sm font-semibold leading-5 text-steel-900">{title}</h3>
          <p className="truncate text-[11px] leading-4 text-steel-500" title={source}>{source}</p>
        </div>
        {badge && <Badge tone="success" className="shrink-0">{badge}</Badge>}
      </div>
      <p className="line-clamp-2 break-words text-xs leading-5 text-steel-600" title={description}>{description}</p>
    </div>
    <div className="flex min-h-12 flex-wrap items-center gap-1 border-t border-steel-100 px-2.5 py-1.5">{children}</div>
  </li>;
}
