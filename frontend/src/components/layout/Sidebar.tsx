import {
  ArrowRight,
  Bot,
  Boxes,
  ChevronDown,
  Database,
  FolderOpen,
  GitBranch,
  LineChart,
  MessageSquare,
  PlusCircle,
  RefreshCw,
  ShieldAlert,
  Sparkles,
  Trash2,
  TrendingUp,
  X,
} from 'lucide-react';
import { useEffect, useId, useRef, useState, type ReactNode } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { useSession } from '@/context/SessionContext';
import { PlatformBrand } from './PlatformBrand';
import { AccountMenu } from '@/components/auth/AccountMenu';
import { AssetArtwork } from '@/components/ui/AssetCards';
import { Button } from '@/components/ui/Button';
import { AnnouncementCenter } from '@/components/announcements/AnnouncementCenter';
import './Sidebar.css';
import { cn } from '@/utils/cn';
import { formatRelative } from '@/utils/format';
import type { SessionSummary } from '@/types';
import { biConversationUrl } from '@/services/biSessions';
import { errorMessage, workspaceUrl, type SpaceSummary } from '@/features/workspace/api';
import type { WorkspaceHistory } from '@/features/workspace/useWorkspaceHistory';

interface ExamplePrompt {
  icon: typeof TrendingUp;
  title: string;
  prompt: string;
}

const EXAMPLES: ExamplePrompt[] = [
  {
    icon: TrendingUp,
    title: '预测温度趋势',
    prompt: '基于我上传的数据，预测未来 24 小时温度的变化趋势，并给出置信区间。',
  },
  {
    icon: ShieldAlert,
    title: '检测异常点',
    prompt: '请帮我检测压力传感器读数中的异常点，并分析潜在原因。',
  },
  {
    icon: LineChart,
    title: '数据趋势分析',
    prompt: '分析流量数据的整体趋势、周期性与稳定性，并生成分析报告。',
  },
  {
    icon: GitBranch,
    title: '相关性分析',
    prompt: '帮我分析温度、压力、流量三个变量之间的相关性与变化点。',
  },
];

/** Top-level view the main panel is currently rendering. Derived from the
 *  URL so the sidebar highlight always matches react-router. */
type AppView = 'chat' | 'datasets' | 'models' | 'agents' | 'workspace';

interface NavEntry {
  view: AppView;
  path: string;
  icon: typeof Database;
  label: string;
  hint: string;
}

const NAV_ENTRIES: NavEntry[] = [
  {
    view: 'datasets',
    path: '/datasets',
    icon: Database,
    label: '我的数据',
    hint: '在线与离线数据源',
  },
  {
    view: 'models',
    path: '/models',
    icon: Boxes,
    label: '我的模型',
    hint: '已训练并保存的模型',
  },
  {
    view: 'agents',
    path: '/agents',
    icon: Bot,
    label: '我的智能体',
    hint: '创建和管理专属智能体',
  },
  {
    view: 'workspace',
    path: '/workspace',
    icon: FolderOpen,
    label: '我的空间',
    hint: '执行任务与管理产物',
  },
];

export function Sidebar({
  workspaceHistory,
  onClose,
  onPickExample,
  onOpenProfile,
}: {
  workspaceHistory: WorkspaceHistory;
  onClose?: () => void;
  onPickExample: (prompt: string) => void;
  onOpenProfile: () => void;
}) {
  const location = useLocation();
  const { pathname, search } = location;
  const navigate = useNavigate();
  const [spaceToDelete, setSpaceToDelete] = useState<SpaceSummary | null>(null);
  const currentLocation = useRef(location);
  useEffect(() => { currentLocation.current = location; }, [location]);
  const {
    streaming,
    sessions,
    sessionsLoading,
    removeSession,
    refreshSessions,
  } = useSession();
  // Derive which top-level view is active from the URL. Falling back to
  // 'chat' keeps the highlight sensible for any /chat[/:id] path.
  const currentView = NAV_ENTRIES.find(({ path }) => pathname === path || pathname.startsWith(`${path}/`))?.view ?? 'chat';

  // Open a past thread by navigating to /chat/:sessionId — ChatRoute's
  // useEffect picks up the change and calls loadSession. We no longer
  // touch SessionContext directly from the sidebar.
  const historyPath = (session: SessionSummary) => session.source === 'bi' && session.app_id ? biConversationUrl(session.app_id, session.session_id, session.factory_id, session.tenant_id) : `/chat/${session.session_id}`;
  const isActive = (session: SessionSummary) => pathname === historyPath(session).split('?')[0];
  const handleOpenSession = (session: SessionSummary) => {
    if (streaming) return;
    navigate(historyPath(session));
  };

  const handleDeleteSession = (e: React.MouseEvent, session: SessionSummary) => {
    // Stop propagation so the row click doesn't also navigate into it.
    e.stopPropagation();
    if (streaming) return;
    // If we're deleting the thread currently open in the URL, navigate to
    // a fresh /chat first so ChatRoute's effect doesn't try to reload a
    // session id the backend just deleted.
    if (isActive(session)) {
      navigate(session.source === 'bi' && session.app_id ? biConversationUrl(session.app_id, undefined, session.factory_id, session.tenant_id) : '/chat', { replace: true });
    }
    void removeSession(session.session_id, session.source);
  };

  const handleDeleteSpace = async (spaceId: string) => {
    await workspaceHistory.remove(spaceId);
    setSpaceToDelete(null);
    if (currentLocation.current.pathname === workspaceUrl(spaceId)) {
      navigate(`/workspace${currentLocation.current.search}`, { replace: true });
    }
  };

  return (
    <aside className="app-sidebar catalog-theme-production flex" aria-label="侧边栏">
      <div className="sidebar-brand">
        <PlatformBrand />
        {onClose && <button type="button" className="sidebar-icon-button sidebar-drawer-close" onClick={onClose} aria-label="关闭侧边栏" title="关闭侧边栏" autoFocus>
          <X size={16} aria-hidden="true" />
        </button>}
      </div>
      <div className="sidebar-top">
        <button type="button" className="sidebar-new-chat" disabled={streaming}
          onClick={() => {
            const currentBi = sessions.find(session => session.source === 'bi' && isActive(session));
            if (currentBi?.app_id) navigate(biConversationUrl(currentBi.app_id, undefined, currentBi.factory_id, currentBi.tenant_id), { state: { newBiConversation: true } });
            else if (pathname.startsWith('/agents/bi/')) navigate(pathname.split('/').slice(0,4).join('/') + search, { state: { newBiConversation: true } });
            else navigate('/chat', { replace: true, state: { startNewSession: true } });
          }}>
          <PlusCircle size={17} strokeWidth={1.6}/><span>新建对话</span><ArrowRight size={16} strokeWidth={1.5}/>
        </button>
      </div>
      <div className="sidebar-scroll">
        <AnnouncementCenter />

        <section aria-label="我的资源">
          <SectionTitle icon={Sparkles} label="我的资源" />
          <nav className="sidebar-stack" aria-label="资源导航">
            {NAV_ENTRIES.map(entry => {
              const isActive = currentView === entry.view;
              const theme = entry.view === 'datasets' ? 'catalog-theme-equipment' : entry.view === 'models' ? 'catalog-theme-equipment catalog-theme-models' : 'catalog-theme-production';
              return <button key={entry.view} type="button" onClick={() => navigate(entry.path)}
                aria-current={isActive ? 'page' : undefined}
                className={`sidebar-card sidebar-nav-card ${theme}`}>
                <AssetArtwork motif={entry.view === 'datasets' ? 'online' : entry.view === 'models' ? 'anomaly_detection' : entry.view === 'workspace' ? 'offline' : 'data_analysis'} />
                <span className="sidebar-icon"><entry.icon size={18} strokeWidth={1.5}/></span>
                <span className="sidebar-nav-copy"><span className="sidebar-nav-title">{entry.label}</span><span className="sidebar-hint">{entry.hint}</span></span>
                <span className="sidebar-arrow"><ArrowRight size={14} strokeWidth={1.5}/></span>
              </button>;
            })}
          </nav>
        </section>

        <HistorySection label="历史对话" icon={MessageSquare} items={sessions} loading={sessionsLoading}
          onRefresh={refreshSessions} refreshDisabled={streaming}
          renderItem={session => {
            const title = session.title || '新对话';
            const detail = [
              session.source === 'bi' ? session.factory_name ?? session.app_name ?? 'BI' : '',
              formatRelative(session.updated_at),
              session.message_count > 0 ? `${session.message_count} 条` : '',
            ].filter(Boolean).join(' · ');
            return <HistoryCard key={`${session.source ?? 'agent'}:${session.session_id}`} icon={MessageSquare}
              title={title} detail={detail} active={isActive(session)} disabled={streaming} onOpen={() => handleOpenSession(session)}>
              <button type="button" onClick={event => handleDeleteSession(event, session)} disabled={streaming}
                title="删除对话" aria-label={`删除对话：${title}`} className="sidebar-icon-button sidebar-delete"><Trash2 size={13} strokeWidth={1.5} /></button>
            </HistoryCard>;
          }}
        />

        <HistorySection label="历史工作" icon={FolderOpen} items={workspaceHistory.spaces ?? []}
          loading={workspaceHistory.loading} error={workspaceHistory.error} onRefresh={workspaceHistory.refresh}
          renderItem={space => {
            const path = workspaceUrl(space.id);
            const title = space.title || '未命名空间';
            return <HistoryCard key={space.id} icon={FolderOpen} title={title}
              detail={formatRelative(space.updated_at)} active={pathname === path} onOpen={() => navigate(path)}>
              <button type="button" onClick={() => setSpaceToDelete(space)}
                title="删除工作" aria-label={`删除工作：${title}`} className="sidebar-icon-button sidebar-delete">
                <Trash2 size={13} strokeWidth={1.5} aria-hidden="true" />
              </button>
            </HistoryCard>;
          }}
        />

        <section aria-label="示例指令">
          <SectionTitle icon={Sparkles} label="示例指令" />
          <div className="sidebar-stack">
            {EXAMPLES.map(ex => <button type="button" key={ex.title} onClick={() => onPickExample(ex.prompt)} disabled={streaming} className="sidebar-card sidebar-example">
              <span className="sidebar-example-heading"><ex.icon size={15} strokeWidth={1.5}/><span>{ex.title}</span><ArrowRight size={12} strokeWidth={1.5}/></span>
              <span className="sidebar-example-description">{ex.prompt}</span>
            </button>)}
          </div>
        </section>
      </div>

      <div className="sidebar-bottom">
        <AccountMenu onOpenProfile={onOpenProfile} />
      </div>
      {spaceToDelete && <DeleteWorkspaceDialog title={spaceToDelete.title || '未命名空间'}
        onClose={() => setSpaceToDelete(null)} onDelete={() => handleDeleteSpace(spaceToDelete.id)} />}
    </aside>
  );
}

function DeleteWorkspaceDialog({ title, onClose, onDelete }: {
  title: string;
  onClose: () => void;
  onDelete: () => Promise<void>;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const descriptionId = useId();
  const [deleting, setDeleting] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    const element = dialog.current;
    element?.showModal();
    return () => element?.close();
  }, []);

  const confirmDelete = async () => {
    setDeleting(true);
    setError('');
    try {
      await onDelete();
    } catch (err) {
      setError(errorMessage(err));
      setDeleting(false);
    }
  };

  return <dialog ref={dialog} role="alertdialog" aria-labelledby={titleId} aria-describedby={descriptionId}
    onCancel={event => { event.preventDefault(); if (!deleting) onClose(); }}
    className="m-auto w-[calc(100%-2rem)] max-w-md rounded-2xl border border-steel-200 bg-white p-5 text-steel-900 shadow-xl backdrop:bg-steel-900/45">
    <h2 id={titleId} className="text-base font-semibold">删除历史工作</h2>
    <p id={descriptionId} className="mt-2 break-words text-sm leading-6 text-steel-700">
      删除「{title}」会一并删除其中的对话、上传文件和任务产物。
    </p>
    {error && <p role="alert" className="mt-2 text-sm text-rose-700">{error}</p>}
    <div className="mt-5 flex justify-end gap-2">
      <Button type="button" size="sm" variant="secondary" autoFocus disabled={deleting} onClick={onClose}>取消</Button>
      <Button type="button" size="sm" variant="danger" loading={deleting} onClick={() => void confirmDelete()}>删除</Button>
    </div>
  </dialog>;
}

const RECENT_HISTORY_COUNT = 3;

function HistorySection<T>({
  label,
  icon: Icon,
  items,
  loading,
  error,
  onRefresh,
  refreshDisabled,
  renderItem,
}: {
  label: string;
  icon: typeof Bot;
  items: T[];
  loading: boolean;
  error?: string;
  onRefresh: () => Promise<void>;
  refreshDisabled?: boolean;
  renderItem: (item: T) => ReactNode;
}) {
  const [expanded, setExpanded] = useState(false);
  const listId = useId();
  const canExpand = items.length > RECENT_HISTORY_COUNT;

  return (
    <section aria-label={label}>
      <div className="sidebar-section-heading">
        {canExpand ? (
          <button type="button" className="sidebar-section-title sidebar-history-toggle"
            aria-expanded={expanded} aria-controls={listId} onClick={() => setExpanded(value => !value)}>
            <Icon size={13} strokeWidth={1.5} aria-hidden="true" />
            {label}
            <ChevronDown size={12} strokeWidth={1.5} className="sidebar-history-chevron" aria-hidden="true" />
          </button>
        ) : <SectionTitle icon={Icon} label={label} inline />}
        <button type="button" onClick={() => void onRefresh()} disabled={loading || refreshDisabled}
          title={`刷新${label}`} aria-label={`刷新${label}`} className="sidebar-icon-button">
          <RefreshCw size={13} strokeWidth={1.5} className={loading ? 'animate-spin' : ''} aria-hidden="true" />
        </button>
      </div>
      {error && <p className="sidebar-empty" role="status">{error}</p>}
      {items.length > 0 ? (
        <ul className="sidebar-stack" id={listId}>
          {(expanded ? items : items.slice(0, RECENT_HISTORY_COUNT)).map(renderItem)}
        </ul>
      ) : !error && <div className="sidebar-empty">{loading ? '加载中…' : `还没有${label}`}</div>}
    </section>
  );
}

function HistoryCard({
  icon: Icon,
  title,
  detail,
  active,
  disabled,
  onOpen,
  children,
}: {
  icon: typeof Bot;
  title: string;
  detail: string;
  active: boolean;
  disabled?: boolean;
  onOpen: () => void;
  children?: ReactNode;
}) {
  return (
    <li className="sidebar-card sidebar-history-card" data-active={active ? 'true' : undefined}>
      <button type="button" disabled={disabled} onClick={onOpen}
        aria-current={active ? 'page' : undefined} className="sidebar-history-open">
        <span className="sidebar-history-icon"><Icon size={15} strokeWidth={1.5} aria-hidden="true" /></span>
        <span className="sidebar-history-copy">
          <span className="sidebar-history-title" title={title}>{title}</span>
          <span className="sidebar-hint">{detail}</span>
        </span>
      </button>
      {children}
    </li>
  );
}

function SectionTitle({
  icon: Icon,
  label,
  inline = false,
}: {
  icon: typeof Bot;
  label: string;
  /** When true, drops the bottom margin so the title can sit on a row
   *  alongside a sibling action button (e.g. the history refresh). */
  inline?: boolean;
}) {
  return <div className={cn('sidebar-section-title', !inline && 'sidebar-section-title-spaced')}><Icon size={13} strokeWidth={1.5}/>{label}</div>;
}
