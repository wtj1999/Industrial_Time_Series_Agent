import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ArrowUpRight, BarChart3, BookOpen, Bot, CalendarClock, Code2, FileText, Folder, FolderOpen, Library, MessageSquare, Plus, Settings2, Terminal, UsersRound } from 'lucide-react';
import { useLocation, useNavigate, useOutletContext, useParams, useSearchParams } from 'react-router-dom';
import { ChatInput } from '@/components/chat/ChatInput';
import type { ChatResource } from '@/components/chat/ChatResourcePicker';
import type { AppOutletContext } from '@/components/layout/AppLayout';
import { Button } from '@/components/ui/Button';
import { Spinner } from '@/components/ui/Spinner';
import { WorkspaceKnowledgePanel } from './knowledge/WorkspaceKnowledgePanel';
import { WorkspaceAutomationPanel } from './WorkspaceAutomationPanel';
import { WorkspaceExpertsPanel } from './WorkspaceExpertsPanel';
import { WorkspaceFilePanel } from './WorkspaceFilePanel';
import { WorkspaceRunCard } from './WorkspaceRunCard';
import { WorkspaceSettingsDialog } from './WorkspaceSettingsDialog';
import { WorkspaceSkillsPanel } from './WorkspaceSkillsPanel';
import { referencedImages } from './workspaceImages';
import {
  createSpace, errorMessage, listChatResources, MAX_QUERY_LENGTH, openExpertChat, readRun, readSpace,
  startRun, stopRun, uploadFile, workspaceUrl, type WorkspaceDetail,
} from './api';

const examples = [
  { title: '生成质检报告', prompt: '读取 inputs 中的质检数据，统计缺陷分布和不良率，生成 Markdown 报告和明细表。', icon: FileText },
  { title: '编写并验证清洗脚本', prompt: '编写一个复用的传感器 CSV 清洗脚本，处理时间戳、缺失值和重复行，用小样本运行验证并保存产物。', icon: Code2 },
  { title: '绘制时序趋势', prompt: '读取 inputs 中的时序数据，分析采样频率和趋势，生成趋势图和统计摘要。', icon: BarChart3 },
];
const workspaceViews = [
  { id: 'workspace', label: '工作区', Icon: Folder },
  { id: 'experts', label: '专家', Icon: UsersRound },
  { id: 'skills', label: '技能', Icon: BookOpen },
  { id: 'automation', label: '自动化', Icon: CalendarClock },
  { id: 'knowledge', label: '知识库', Icon: Library },
] as const;

export function WorkspacePage() {
  const { spaceId } = useParams();
  const navigate = useNavigate();
  const location = useLocation();
  const [params, setParams] = useSearchParams();
  const view = workspaceViews.find(item => item.id === params.get('view'))?.id ?? 'workspace';
  const showExperts = view === 'experts';
  const initialPrompt = typeof location.state?.workspacePrompt === 'string' ? location.state.workspacePrompt : '';
  const { workspaceHistory } = useOutletContext<AppOutletContext>();
  const { spaces, refresh: refreshHistory } = workspaceHistory;
  const [createError, setCreateError] = useState('');
  const [creating, setCreating] = useState(false);
  const listError = view === 'workspace' && !spaceId && !spaces ? workspaceHistory.error : '';

  useEffect(() => {
    if (view === 'workspace' && !spaceId && spaces?.[0]) navigate(workspaceUrl(spaces[0].id), { replace: true });
  }, [navigate, view, spaceId, spaces]);

  useEffect(() => {
    if (initialPrompt && view === 'workspace' && spaceId) {
      navigate(location.pathname, { replace: true });
    }
  }, [initialPrompt, location.pathname, navigate, spaceId, view]);

  const openChat = async (expertId: string, fresh = false, prompt = '') => {
    const space = await openExpertChat(expertId, fresh);
    void refreshHistory();
    navigate(workspaceUrl(space.id), { state: prompt ? { workspacePrompt: prompt } : null });
  };

  const newSpace = async () => {
    setCreating(true);
    setCreateError('');
    try {
      const created = await createSpace();
      void refreshHistory();
      navigate(workspaceUrl(created.id));
    } catch (err) {
      setCreateError(errorMessage(err));
    } finally {
      setCreating(false);
    }
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-3 bg-steel-50/70 p-3 sm:gap-4 sm:p-5">
      <header className="surface flex shrink-0 flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-5">
        <div className="flex min-w-0 items-center gap-3">
          <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-brand-50 text-brand-600" aria-hidden="true"><FolderOpen size={21} /></span>
          <div className="min-w-0">
            <h1 className="text-base font-semibold text-steel-900">我的空间</h1>
            <p className="text-xs text-steel-500">工业工作空间智能体</p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2 sm:gap-3">
          <div role="group" aria-label="我的空间视图" className="flex flex-wrap gap-0.5 rounded-lg bg-steel-100 p-0.5">
            {workspaceViews.map(({ label, Icon, id }) => <button key={id} type="button" aria-pressed={view === id}
              onClick={() => { if (view !== id) setParams(id === 'workspace' ? {} : { view: id }); }}
              className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-md px-2.5 py-1.5 text-xs text-steel-600 hover:text-brand-700 focus-visible:outline-brand-500 aria-pressed:bg-white aria-pressed:font-medium aria-pressed:text-brand-700">
              <Icon size={14} aria-hidden="true" /> {label}
            </button>)}
          </div>
          <Button size="sm" loading={creating} onClick={() => void newSpace()}><Plus size={15} aria-hidden="true" /> 新建空间</Button>
        </div>
      </header>
      {(createError || listError) && <div className="flex flex-wrap items-center gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700" role="alert">
        {createError || listError}
        {listError && <Button size="sm" variant="secondary" onClick={() => void refreshHistory()}>重试</Button>}
      </div>}
      {view === 'skills' ? <WorkspaceSkillsPanel />
      : view === 'automation' ? <WorkspaceAutomationPanel onOpenSpace={id => navigate(workspaceUrl(id))}
        onExample={(id, prompt) => openChat(id, false, prompt)} onExperts={() => setParams({ view: 'experts' })} onChanged={refreshHistory} />
      : view === 'knowledge' ? <WorkspaceKnowledgePanel />
      : spaceId ? <WorkspaceConversation key={spaceId} id={spaceId} showExperts={showExperts} initialPrompt={initialPrompt} onChat={openChat} onRunStarted={refreshHistory} />
      : showExperts ? <WorkspaceExpertsPanel onChat={openChat} /> : spaces ? (
        <section className="surface grid min-h-0 flex-1 place-items-center p-6 text-center">
          <div className="max-w-md">
            <span className="mx-auto grid h-14 w-14 place-items-center rounded-2xl border border-brand-100 bg-brand-50 text-brand-600" aria-hidden="true"><Terminal size={27} /></span>
            <h2 className="mt-4 text-lg font-semibold text-steel-900">创建一个工作空间</h2>
            <p className="mt-2 text-sm leading-6 text-steel-600">和小时开始一段新对话，上传数据或直接描述要完成的任务。</p>
            <Button className="mt-5" loading={creating} onClick={() => void newSpace()}><Plus size={16} /> 新建工作空间</Button>
          </div>
        </section>
      ) : !listError && <div className="grid flex-1 place-items-center"><Spinner className="h-5 w-5" label="加载工作空间…" /></div>}
    </div>
  );
}

function WorkspaceConversation({ id, showExperts, initialPrompt, onChat, onRunStarted }: {
  id: string;
  showExperts: boolean;
  initialPrompt: string;
  onChat: (expertId: string, fresh?: boolean) => Promise<void>;
  onRunStarted: () => Promise<void>;
}) {
  const [space, setSpace] = useState<WorkspaceDetail | null>(null);
  const [error, setError] = useState('');
  const [progressError, setProgressError] = useState('');
  const [pending, setPending] = useState<'submit' | 'upload' | 'chat' | null>(null);
  const [injectedText, setInjectedText] = useState(initialPrompt);
  const [filesOpen, setFilesOpen] = useState(false);
  const [catalogRevision, setCatalogRevision] = useState(0);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const scroll = useRef<HTMLDivElement>(null);
  const followActivity = useRef(true);
  const uploadedImages = useRef(new WeakMap<File, { spaceId: string; path: string }>());
  const running = space?.runs.find(run => run.status === 'running');
  const runId = running?.id;
  const isAutomationSpace = space?.automation;
  const waitingForAnswer = Boolean(running?.progress.question);
  const runs = space?.runs;
  const files = space?.files;
  const images = useMemo(() => referencedImages(runs ?? [], files ?? []), [runs, files]);
  const revision = runs?.reduce((current, run) => run.status === 'completed' || run.status === 'partial' ? run.id : current, '') ?? '';

  const refresh = useCallback(async (signal?: AbortSignal) => {
    const result = await readSpace(id, signal);
    if (!signal?.aborted) {
      setSpace(result);
    }
  }, [id]);

  const refreshFiles = () => {
    setError('');
    void refresh().catch(err => setError(errorMessage(err)));
  };

  useEffect(() => {
    const controller = new AbortController();
    void refresh(controller.signal).catch(err => {
      if (!controller.signal.aborted) setError(errorMessage(err));
    });
    return () => controller.abort();
  }, [refresh]);

  useEffect(() => {
    if (!isAutomationSpace || runId || pending) return;
    const controller = new AbortController();
    let timer: number;
    const poll = async () => {
      if (!document.hidden) await refresh(controller.signal).catch(() => {});
      if (!controller.signal.aborted) timer = window.setTimeout(() => void poll(), 2500);
    };
    timer = window.setTimeout(() => void poll(), 2500);
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [isAutomationSpace, pending, refresh, runId]);

  useEffect(() => {
    if (!runId) return;
    const controller = new AbortController();
    let timer: number | undefined;
    const poll = async () => {
      let delay = 900;
      try {
        const run = await readRun(id, runId, controller.signal);
        if (controller.signal.aborted) return;
        setProgressError('');
        if (run.status !== 'running') {
          await refresh(controller.signal);
          return;
        }
        setSpace(current => current && { ...current, runs: current.runs.map(previous => previous.id === runId ? run : previous) });
      } catch {
        if (controller.signal.aborted) return;
        setProgressError('暂时无法刷新执行进度，正在重试…');
        delay = 2500;
      }
      if (!controller.signal.aborted) timer = window.setTimeout(() => void poll(), delay);
    };
    void poll();
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [id, refresh, runId]);

  useEffect(() => {
    if (!showExperts && !filesOpen && followActivity.current && scroll.current) scroll.current.scrollTop = scroll.current.scrollHeight;
  }, [filesOpen, showExperts, space?.runs]);

  const clearInjected = useCallback(() => setInjectedText(''), []);
  const loadResources = useCallback((signal: AbortSignal) => listChatResources(id, signal), [id]);
  const submit = async (query: string, attachments: File[], resources: ChatResource[]) => {
    if (query.length > MAX_QUERY_LENGTH) {
      setError(`任务描述最多 ${MAX_QUERY_LENGTH} 字符`);
      return false;
    }
    setError('');
    setPending('submit');
    try {
      const paths: string[] = [];
      for (const file of attachments) {
        const uploaded = uploadedImages.current.get(file);
        if (uploaded?.spaceId === id) {
          paths.push(uploaded.path);
          continue;
        }
        const added = await uploadFile(id, file, true);
        uploadedImages.current.set(file, { spaceId: id, path: added.path });
        paths.push(added.path);
        setSpace(current => current?.id === id ? { ...current, files: [...current.files, added] } : current);
      }
      const run = await startRun(id, query, paths, resources.map(({ kind, id }) => ({ kind, id })));
      followActivity.current = true;
      setSpace(current => current?.id === id ? { ...current, runs: [...current.runs, run] } : current);
      void onRunStarted();
      return true;
    } catch (err) {
      setError(errorMessage(err));
      void refresh().catch(() => {});
      return false;
    } finally {
      setPending(null);
    }
  };

  const upload = async (file: File) => {
    setError('');
    setPending('upload');
    try {
      const added = await uploadFile(id, file);
      setSpace(current => current && { ...current, files: [...current.files, added].sort((a, b) => a.path.localeCompare(b.path)) });
    } catch (err) {
      setError(errorMessage(err));
      void refresh().catch(() => {});
    } finally {
      setPending(null);
    }
  };

  const busy = !!runId || pending !== null;
  const expert = space?.expert;
  const retired = !!expert?.retired;
  const expertsPanel = showExperts && <WorkspaceExpertsPanel spaceId={space && !expert ? id : undefined}
    active={busy} revision={catalogRevision} onChat={onChat} />;
  if (!space) return <>{expertsPanel}{!showExperts && <div className="surface grid min-h-0 flex-1 place-items-center p-6">
    {error ? <div className="text-center" role="alert">
      <p className="mb-3 text-sm text-rose-700">{error}</p>
      <Button variant="secondary" onClick={refreshFiles}>重新加载</Button>
    </div> : <Spinner className="h-5 w-5" label="读取工作空间…" />}
  </div>}</>;

  const suggestions = expert ? expert.quick_prompts.map(item => ({ ...item, icon: MessageSquare })) : examples;
  const newExpertChat = async () => {
    if (!expert || pending) return;
    setPending('chat');
    setError('');
    try {
      await onChat(expert.id, true);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setPending(null);
    }
  };

  return (
    <>
    {expertsPanel}
    <div className={showExperts ? 'hidden' : 'flex min-h-0 flex-1 flex-col gap-3'}>
      <header className="surface flex shrink-0 flex-wrap items-center justify-between gap-x-4 gap-y-2 px-3 py-2.5 sm:px-4">
        <div className="flex min-w-0 flex-1 items-center gap-2">
          {expert && <Bot size={18} className="shrink-0 text-brand-600" aria-hidden="true" />}
          <div className="min-w-0">
            <h2 className="truncate text-sm font-semibold text-steel-800" title={expert?.title ?? space.title}>{expert?.title ?? space.title}</h2>
            {expert && space.title !== expert.title && <p className="truncate text-xs text-steel-500" title={space.title}>{space.title}</p>}
          </div>
          {!expert && <span className="hidden shrink-0 items-center gap-1 rounded-md bg-steel-50 px-1.5 py-0.5 text-[11px] text-steel-600 sm:inline-flex">
            <Terminal size={12} aria-hidden="true" /> Docker 沙箱
          </span>}
        </div>
        <div className="flex flex-wrap gap-2">
          <Button type="button" size="sm" variant={filesOpen ? 'subtle' : 'secondary'} className="xl:hidden"
            aria-pressed={filesOpen} onClick={() => setFilesOpen(open => !open)}>
            <Folder size={14} aria-hidden="true" /> 工作区文件
            {space.files.length > 0 && <span className="text-steel-500">{space.files.length}</span>}
          </Button>
          {expert && !expert.archived && <Button type="button" size="sm" variant="secondary" loading={pending === 'chat'}
            disabled={pending !== null} onClick={() => void newExpertChat()}><Plus size={15} aria-hidden="true" /> 新建对话</Button>}
          {!retired && <Button type="button" size="sm" variant="secondary" aria-haspopup="dialog" onClick={() => setSettingsOpen(true)}>
            <Settings2 size={15} aria-hidden="true" /> {expert ? '空间设置' : '协作设置'}
          </Button>}
        </div>
      </header>
      {(error || progressError) && <p role="alert" className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">{error || progressError}</p>}
      <div className="grid min-h-0 flex-1 gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(290px,340px)]">
        <section aria-label={expert ? '专家对话' : '工作空间对话'} className={`surface min-h-0 min-w-0 flex-col overflow-hidden ${filesOpen ? 'hidden' : 'flex'} xl:flex`}>
          <div ref={scroll} className="min-h-0 flex-1 overflow-y-auto px-3 py-4 sm:px-5"
            onScroll={event => { const element = event.currentTarget; followActivity.current = element.scrollHeight - element.scrollTop - element.clientHeight < 80; }}>
            {space.runs.length ? <div className="mx-auto max-w-3xl space-y-6">{space.runs.map(run => (
              <WorkspaceRunCard key={run.id} run={run} spaceId={id} imagePaths={images.get(run.id)} revision={revision}
                expertTitle={expert?.title} uploading={pending === 'upload'} />
            ))}</div> : (
              <div className="mx-auto flex max-w-2xl flex-col items-center px-1 py-7 text-center sm:py-12">
                {expert ? <Bot size={30} className="text-brand-600" aria-hidden="true" /> : <Terminal size={30} className="text-brand-600" aria-hidden="true" />}
                <h3 className="mt-3 text-base font-semibold text-steel-900">{expert ? `与「${expert.title}」对话` : '你想在这里完成什么任务？'}</h3>
                <p className="mt-2 break-words text-sm leading-6 text-steel-600">
                  {expert ? expert.welcome_message || expert.description : '在工作区添加数据，也可以直接描述要生成的脚本或文件。'}
                </p>
                {suggestions.length > 0 && <div className="mt-5 grid w-full gap-2 sm:grid-cols-3">
                  {suggestions.map(({ title, prompt, icon: Icon }, index) => (
                    <button key={`${index}-${title}`} type="button" onClick={() => setInjectedText(prompt)} className="flex items-center gap-2 rounded-xl border border-steel-200 bg-steel-50/50 px-3 py-3 text-left text-xs text-steel-700 hover:border-brand-200 hover:bg-brand-50 focus-visible:outline-brand-500">
                      <Icon size={15} className="shrink-0 text-brand-600" aria-hidden="true" /><span className="min-w-0 flex-1 break-words">{title}</span><ArrowUpRight size={13} className="shrink-0 text-steel-400" aria-hidden="true" />
                    </button>
                  ))}
                </div>}
              </div>
            )}
          </div>
          {retired ? <p className="border-t border-steel-100 px-4 py-3 text-xs text-steel-600">
            此专家已归档。可查看历史对话和工作区文件，或从「我的专家」打开通用助手的新对话。
          </p> : <ChatInput key={id} streaming={!!runId} disabled={pending !== null} imageAttachments injectedText={injectedText} onConsumeInjected={clearInjected}
            loadResources={expert ? loadResources : undefined}
            onSubmit={submit} onStop={() => {
              if (runId) void stopRun(id, runId).catch(err => setError(errorMessage(err)));
            }} placeholder={expert ? `给「${expert.title}」发消息` : '描述要分析、编写或执行的任务'}
            footerText={expert ? '/ 技能、知识库 · @ 子智能体' : '回车发送 · Shift+Enter 换行'}
            busyText={running?.progress.question ? '等待你的回答' : '智能体处理请求中'} stopTitle="停止任务" />}
        </section>
        <WorkspaceFilePanel id={id} files={space.files} revision={revision}
          busy={Boolean(runId && !waitingForAnswer) || pending !== null || retired} uploading={pending === 'upload'}
          onUpload={file => void upload(file)} onRefresh={refreshFiles} className={`${filesOpen ? 'flex' : 'hidden'} xl:flex`} />
      </div>
      {settingsOpen && !showExperts && <WorkspaceSettingsDialog spaceId={id} title={space.title} active={busy} direct={!!expert}
        onClose={() => setSettingsOpen(false)} onSaved={() => setCatalogRevision(value => value + 1)} />}
    </div>
    </>
  );
}
