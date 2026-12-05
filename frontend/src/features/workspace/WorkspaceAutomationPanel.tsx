import { useEffect, useState } from 'react';
import { ArrowUpRight, CalendarClock, Clock3, History, Play, Plus, RefreshCw } from 'lucide-react';
import { Button } from '@/components/ui/Button';
import { Spinner } from '@/components/ui/Spinner';
import {
  createAutomation, deleteAutomation, errorMessage, listAutomationRuns, listAutomations, listExpertProfiles, readRun,
  runAutomationNow, updateAutomation, type WorkspaceAutomation, type WorkspaceAutomationDefinition,
  type WorkspaceAutomationExecution, type WorkspaceExpertProfile, type WorkspaceRun,
} from './api';
import { WorkspaceAutomationEditor } from './WorkspaceAutomationEditor';
import { WorkspaceResourceDrawer } from './WorkspaceResourceDrawer';
import { WorkspaceRunCard } from './WorkspaceRunCard';

const examples = [
  '每个工作日 09:00 提醒我检查前一天的告警。',
  '每周五 17:00 读取关联工作空间 inputs 中的时序数据，生成一份周报。',
  '每隔 6 小时分析工作空间中的采样数据，将统计摘要保存到 outputs。',
];

const executionLabels: Record<WorkspaceAutomationExecution['status'], string> = {
  queued: '排队中', running: '执行中', waiting: '待确认', completed: '已完成', partial: '部分完成',
  failed: '失败', stopped: '已停止', skipped: '已跳过', canceled: '已取消',
};

function ExecutionStatus({ execution }: { execution: WorkspaceAutomationExecution }) {
  const tone = execution.status === 'completed' ? 'bg-emerald-50 text-emerald-700'
    : execution.status === 'failed' ? 'bg-rose-50 text-rose-700'
    : execution.status === 'waiting' || execution.status === 'partial' ? 'bg-amber-50 text-amber-800'
    : 'bg-steel-100 text-steel-700';
  return <span className={`inline-flex shrink-0 items-center rounded-full px-2 py-0.5 text-xs ${tone}`}>{executionLabels[execution.status]}</span>;
}

function formatTime(value: number | string, timezone: string) {
  const date = new Date(typeof value === 'number' ? value * 1000 : value);
  try {
    return new Intl.DateTimeFormat('zh-CN', {
      year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23', timeZone: timezone,
    }).format(date);
  } catch {
    return Number.isNaN(date.getTime()) ? '—' : `${date.toISOString().slice(0, 19).replace('T', ' ')} UTC`;
  }
}

function scheduleLabel(trigger: string) {
  const separator = trigger.indexOf(':');
  const value = trigger.slice(separator + 1);
  if (trigger.startsWith('date:')) return `执行一次 · ${value.replace('T', ' ')}`;
  if (trigger.startsWith('interval:')) return `每隔 ${value} 秒`;
  return `Cron · ${value}`;
}

export function WorkspaceAutomationPanel({ onOpenSpace, onExample, onExperts, onChanged }: {
  onOpenSpace: (spaceId: string) => void;
  onExample: (expertId: string, prompt: string) => Promise<void>;
  onExperts: () => void;
  onChanged: () => Promise<void>;
}) {
  const [jobs, setJobs] = useState<WorkspaceAutomation[] | null>(null);
  const [profiles, setProfiles] = useState<WorkspaceExpertProfile[] | null>(null);
  const [expertId, setExpertId] = useState('');
  const [editing, setEditing] = useState<WorkspaceAutomation | 'new' | null>(null);
  const [historyId, setHistoryId] = useState('');
  const [removing, setRemoving] = useState<WorkspaceAutomation | null>(null);
  const [busy, setBusy] = useState('');
  const [revision, setRevision] = useState(0);
  const [jobsError, setJobsError] = useState('');
  const [profilesError, setProfilesError] = useState('');
  const [actionError, setActionError] = useState('');
  const [notice, setNotice] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    void listExpertProfiles(controller.signal).then(result => {
      if (!controller.signal.aborted) { setProfiles(result); setProfilesError(''); }
    }).catch(error => {
      if (!controller.signal.aborted) setProfilesError(errorMessage(error));
    });
    return () => controller.abort();
  }, [revision]);

  useEffect(() => {
    if (busy) return;
    const controller = new AbortController();
    let timer: number | undefined;
    const poll = async () => {
      try {
        const list = await listAutomations(controller.signal);
        if (!controller.signal.aborted) { setJobs(list); setJobsError(''); }
      } catch (error) {
        if (!controller.signal.aborted) setJobsError(errorMessage(error));
      } finally {
        if (!controller.signal.aborted) timer = window.setTimeout(() => void poll(), 2500);
      }
    };
    void poll();
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [busy, revision]);

  const mutate = async (key: string, action: () => Promise<void>, success?: string) => {
    setBusy(key);
    setActionError('');
    setNotice('');
    try {
      await action();
      if (success) setNotice(success);
    } catch (error) {
      setActionError(errorMessage(error));
    } finally {
      setBusy('');
    }
  };

  const save = (values: WorkspaceAutomationDefinition & { expert_id: string }) => void mutate('save', async () => {
    const { expert_id, ...definition } = values;
    const saved = editing && editing !== 'new'
      ? await updateAutomation(editing.id, definition) : await createAutomation({ expert_id, ...definition });
    setJobs(current => [saved, ...(current ?? []).filter(job => job.id !== saved.id)]);
    setEditing(null);
    void onChanged();
  }, editing === 'new' ? '定时任务已创建' : '定时任务已更新');

  const toggle = (job: WorkspaceAutomation, enabled: boolean) => {
    const replace = (updated: WorkspaceAutomation) => {
      setJobs(current => current?.map(item => item.id === updated.id ? updated : item) ?? null);
    };
    replace({ ...job, enabled, next_run_at: enabled ? job.next_run_at : null });
    void mutate(job.id, async () => {
      try {
        replace(await updateAutomation(job.id, { enabled }));
      } catch (error) {
        replace(job);
        throw error;
      }
    });
  };

  const filtered = (jobs ?? []).filter(job => !expertId || job.expert_id === expertId);
  const exampleExpert = expertId || profiles?.[0]?.id;
  const historyJob = jobs?.find(job => job.id === historyId);
  const reload = () => setRevision(value => value + 1);
  const loadError = jobsError || profilesError;
  const actionAlert = actionError && <p role="alert" className="rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700">{actionError}</p>;

  return (
    <section className="surface flex min-h-0 flex-1 flex-col overflow-hidden" aria-label="自动化">
      <header className="flex shrink-0 flex-wrap items-start justify-between gap-3 border-b border-steel-100 px-4 py-4 sm:px-5">
        <div><h2 className="text-lg font-semibold text-steel-900">自动化</h2>
          <p className="mt-1 text-xs text-steel-500">安排专家定期执行任务或发送站内提醒。</p></div>
        <div className="flex items-center gap-2">
          <Button size="sm" variant="secondary" title="刷新定时任务" onClick={reload}><RefreshCw size={14} /> 刷新</Button>
          <Button size="sm" disabled={!profiles?.length || !!busy} onClick={() => { setActionError(''); setEditing('new'); }}><Plus size={15} /> 创建定时任务</Button>
        </div>
      </header>
      <div className="min-h-0 flex-1 overflow-auto px-4 py-4 sm:px-5">
        {profiles && profiles.length > 0 && <div className="mb-4 flex flex-wrap items-center gap-1.5" role="group" aria-label="按专家筛选">
          {[{ id: '', title: '全部专家' }, ...profiles].map(profile =>
            <button key={profile.id} type="button" aria-pressed={expertId === profile.id} onClick={() => { setExpertId(profile.id); setNotice(''); }}
              className="rounded-full border border-steel-200 px-3 py-1.5 text-xs text-steel-600 hover:border-brand-200 focus-visible:outline-brand-500 aria-pressed:border-brand-200 aria-pressed:bg-brand-50 aria-pressed:font-medium aria-pressed:text-brand-700">{profile.title}</button>)}
        </div>}
        {loadError && <div role="alert" className="mb-3 flex flex-wrap items-center gap-2 rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700">
          {loadError} <Button variant="secondary" size="sm" onClick={reload}>重试</Button>
        </div>}
        {!editing && !removing && actionAlert}
        {notice && <p role="status" className="mb-3 rounded-lg bg-brand-50 px-3 py-2 text-sm text-brand-700">{notice}</p>}
        {jobs === null || profiles === null ? !loadError && <div className="grid min-h-48 place-items-center"><Spinner className="h-5 w-5" label="加载定时任务…" /></div>
        : filtered.length === 0 ? <div className="mx-auto flex max-w-xl flex-col items-center px-3 py-10 text-center sm:py-14">
          <span className="grid h-14 w-14 place-items-center rounded-2xl bg-brand-50 text-brand-600"><CalendarClock size={26} aria-hidden="true" /></span>
          <h3 className="mt-4 text-base font-semibold text-steel-900">{exampleExpert ? '开启第一个定时任务' : '先创建一位专家'}</h3>
          {exampleExpert ? <><p className="mt-1 text-sm text-steel-500">选择示例，在专家对话里创建计划。</p>
            <div className="mt-5 grid w-full gap-2">
              {examples.map(prompt => <button type="button" key={prompt} disabled={!!busy}
                onClick={() => void mutate('example', () => onExample(exampleExpert, prompt))}
                className="flex items-center justify-between gap-3 rounded-xl border border-steel-200 px-4 py-3 text-left text-sm text-steel-700 hover:border-brand-200 hover:bg-brand-50 focus-visible:outline-brand-500">
                {prompt}<ArrowUpRight size={15} className="shrink-0" aria-hidden="true" />
              </button>)}
            </div></> : <Button className="mt-4" onClick={onExperts}>打开专家列表</Button>}
        </div> : <div className="grid gap-3 xl:grid-cols-2">
          {filtered.map(job => {
            const execution = job.active_execution || job.latest_execution;
            return <article key={job.id} className="flex min-w-0 flex-col rounded-xl border border-steel-200 bg-white p-4">
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <h3 className="break-words text-sm font-semibold text-steel-900">{job.name}</h3>
                  <p className="mt-1 text-xs text-steel-500">{job.expert_title} · {job.task_type === 'text' ? '固定提醒' : '专家执行'}{job.expert_archived && ' · 专家已归档'}</p>
                </div>
                <label className="flex shrink-0 items-center gap-1.5 text-xs text-steel-600">
                  <input type="checkbox" role="switch" aria-label={`启用 ${job.name}`} className="accent-brand-600" checked={job.enabled}
                    disabled={!!busy || job.expert_archived} onChange={event => toggle(job, event.target.checked)} /> {job.enabled ? '已启用' : '已停用'}
                </label>
              </div>
              <p className="my-3 line-clamp-2 break-words text-sm leading-6 text-steel-700">{job.prompt}</p>
              <div className="space-y-1.5 rounded-xl bg-steel-50 px-3 py-2 text-xs text-steel-600">
                <p className="flex items-center gap-1.5 break-words"><Clock3 size={14} className="shrink-0" /> {scheduleLabel(job.trigger)} · {job.timezone}</p>
                <p>下次执行 · {job.next_run_at === null ? '—' : formatTime(job.next_run_at, job.timezone)}</p>
                <div className="flex flex-wrap items-center gap-2">
                  <span>{job.active_execution ? '当前执行' : '最近执行'} · {execution ? formatTime(execution.created_at, job.timezone) : '—'}</span>
                  {execution && <ExecutionStatus execution={execution} />}
                </div>
              </div>
              <div className="mt-auto flex flex-wrap gap-1.5 pt-3">
                <Button size="sm" variant="secondary" onClick={() => onOpenSpace(job.space_id)}>
                  <ArrowUpRight size={14} /> {execution?.status === 'waiting' ? '打开空间回答' : '打开空间'}
                </Button>
                <Button size="sm" variant="secondary" onClick={() => setHistoryId(job.id)}><History size={14} /> 运行记录</Button>
                <Button size="sm" variant="secondary" disabled={!!busy || job.expert_archived} onClick={() => { setActionError(''); setEditing(job); }}>编辑</Button>
                <Button size="sm" variant="ghost" disabled={!!busy} className="text-rose-700" onClick={() => { setActionError(''); setRemoving(job); }}>删除</Button>
                <Button size="sm" className="sm:ml-auto" disabled={!!busy || !!job.active_execution || job.expert_archived}
                  loading={busy === `run-${job.id}`} onClick={() => void mutate(`run-${job.id}`, async () => { await runAutomationNow(job.id); }, '已提交执行，结果会写入关联空间。')}>
                  <Play size={14} /> 立即运行
                </Button>
              </div>
            </article>;
          })}
        </div>}
      </div>
      {editing && profiles && <WorkspaceAutomationEditor key={editing === 'new' ? editing : editing.id} job={editing === 'new' ? undefined : editing}
        profiles={profiles} selectedExpert={expertId} busy={busy === 'save'} error={actionError} onClose={() => { setEditing(null); setActionError(''); }} onSave={save} />}
      {removing && <WorkspaceResourceDrawer title="删除定时任务" subtitle={removing.name} busy={busy === 'delete'}
        onClose={() => { setRemoving(null); setActionError(''); }} footer={<>
          <Button size="sm" variant="secondary" disabled={busy === 'delete'} onClick={() => { setRemoving(null); setActionError(''); }}>取消</Button>
          <Button size="sm" variant="danger" loading={busy === 'delete'} onClick={() => void mutate('delete', async () => {
            await deleteAutomation(removing.id);
            setJobs(current => current?.filter(job => job.id !== removing.id) ?? null);
            setRemoving(null);
          }, '定时任务已删除')}>删除任务</Button>
        </>}>
        {actionAlert}
        <p className="text-sm leading-6 text-steel-700">删除后停止调度。执行结果可以从「历史工作」中的关联空间查看。</p>
      </WorkspaceResourceDrawer>}
      {historyJob && <AutomationHistory key={historyJob.id} job={historyJob} onClose={() => setHistoryId('')} onOpenSpace={onOpenSpace} />}
    </section>
  );
}

function AutomationHistory({ job, onClose, onOpenSpace }: {
  job: WorkspaceAutomation;
  onClose: () => void;
  onOpenSpace: (id: string) => void;
}) {
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState<{ items: WorkspaceAutomationExecution[]; has_more: boolean } | null>(null);
  const [selectedRun, setSelectedRun] = useState('');
  const [result, setResult] = useState<WorkspaceRun | null>(null);
  const [error, setError] = useState('');
  const lastExecution = job.latest_execution?.id;
  const lastStatus = job.latest_execution?.status;
  const activeStatus = job.active_execution?.status;

  useEffect(() => {
    const controller = new AbortController();
    void listAutomationRuns(job.id, offset, controller.signal).then(response => {
      if (!controller.signal.aborted) { setPage(response); setError(''); }
    }).catch(err => { if (!controller.signal.aborted) setError(errorMessage(err)); });
    return () => controller.abort();
  }, [job.id, offset, lastExecution, lastStatus, activeStatus]);

  useEffect(() => {
    if (!selectedRun) return;
    const controller = new AbortController();
    void readRun(job.space_id, selectedRun, controller.signal).then(response => {
      if (!controller.signal.aborted) setResult(response);
    }).catch(err => { if (!controller.signal.aborted) setError(errorMessage(err)); });
    return () => controller.abort();
  }, [job.space_id, selectedRun]);

  return <WorkspaceResourceDrawer title="运行记录" subtitle={job.name} onClose={onClose} footer={
    <Button variant="secondary" size="sm" onClick={() => onOpenSpace(job.space_id)}><ArrowUpRight size={14} /> 打开工作空间</Button>
  }>
    {error && <p role="alert" className="mb-3 text-sm text-rose-700">{error}</p>}
    {!page ? !error && <Spinner className="h-5 w-5" label="加载运行记录…" /> : page.items.length === 0 ?
      <p className="text-sm text-steel-500">这条计划还没有运行记录。</p> : <ul className="space-y-2">
        {page.items.map(execution => <li key={execution.id} className="rounded-xl border border-steel-200 px-3 py-2">
          <div className="flex flex-wrap items-center gap-2 text-sm text-steel-800">
            <span>{execution.scheduled_at === null ? '手动运行' : '计划触发'} · {formatTime(execution.scheduled_at ?? execution.created_at, job.timezone)}</span>
            <ExecutionStatus execution={execution} />
            {execution.run_id && ['completed', 'partial', 'failed', 'stopped'].includes(execution.status) &&
              <Button size="sm" variant="ghost" className="ml-auto" onClick={() => { setResult(null); setSelectedRun(selectedRun === execution.run_id ? '' : execution.run_id!); }}>查看结果</Button>}
          </div>
          {execution.error && <p className="mt-1 break-words text-xs text-steel-600">{execution.error}</p>}
          {selectedRun && selectedRun === execution.run_id && <div className="mt-3">
            {result?.id === selectedRun ? <WorkspaceRunCard run={result} spaceId={job.space_id} revision={result.id} expertTitle={job.expert_title} uploading={false} />
              : !error && <Spinner className="h-4 w-4" label="加载执行结果…" />}
          </div>}
        </li>)}
      </ul>}
    {page && (offset > 0 || page.has_more) && <div className="mt-3 flex gap-2">
      <Button size="sm" variant="secondary" disabled={offset === 0} onClick={() => setOffset(value => Math.max(0, value - 20))}>上一页</Button>
      <Button size="sm" variant="secondary" disabled={!page.has_more} onClick={() => setOffset(value => value + 20)}>下一页</Button>
    </div>}
  </WorkspaceResourceDrawer>;
}
