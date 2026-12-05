import { useId, useState } from 'react';
import { Button } from '@/components/ui/Button';
import { MAX_QUERY_LENGTH, type WorkspaceAutomation, type WorkspaceAutomationDefinition, type WorkspaceExpertProfile } from './api';
import { WorkspaceResourceDrawer } from './WorkspaceResourceDrawer';

const scheduleDefaults = { cron: '0 9 * * *', interval: '3600', date: '' };
type ScheduleKind = keyof typeof scheduleDefaults;
const field = 'w-full rounded-lg border border-steel-200 bg-white px-3 py-2 text-sm text-steel-900 focus-visible:outline-brand-500 disabled:bg-steel-50';

export function WorkspaceAutomationEditor({ job, profiles, selectedExpert, busy, error, onClose, onSave }: {
  job?: WorkspaceAutomation;
  profiles: WorkspaceExpertProfile[];
  selectedExpert: string;
  busy: boolean;
  error: string;
  onClose: () => void;
  onSave: (values: WorkspaceAutomationDefinition & { expert_id: string }) => void;
}) {
  const formId = useId();
  const timezoneListId = useId();
  const separator = job?.trigger.indexOf(':') ?? -1;
  const [kind, setKind] = useState<ScheduleKind>(job ? job.trigger.slice(0, separator) as ScheduleKind : 'cron');
  const [value, setValue] = useState(job ? job.trigger.slice(separator + 1).trim() : scheduleDefaults.cron);
  const [expertId, setExpertId] = useState(job?.expert_id || selectedExpert || profiles[0]?.id || '');
  const [name, setName] = useState(job?.name ?? '');
  const [prompt, setPrompt] = useState(job?.prompt ?? '');
  const [timezone, setTimezone] = useState(job?.timezone ?? 'Asia/Shanghai');
  const [taskType, setTaskType] = useState(job?.task_type ?? 'agent');
  const [enabled, setEnabled] = useState(job?.enabled ?? true);
  const explicitOffset = job?.trigger.startsWith('date:') && /(?:Z|[+-]\d{2}:?\d{2})$/i.test(job.trigger);

  return (
    <WorkspaceResourceDrawer title={job ? '编辑定时任务' : '创建定时任务'} busy={busy} onClose={onClose}
      footer={<>
        <Button variant="secondary" size="sm" disabled={busy} onClick={onClose}>取消</Button>
        <Button type="submit" form={formId} size="sm" loading={busy}>{job ? '保存' : '创建任务'}</Button>
      </>}>
      <form id={formId} className="space-y-4" onSubmit={event => {
        event.preventDefault();
        onSave({ expert_id: expertId, name: name.trim(), prompt: prompt.trim(), trigger: `${kind}:${value.trim()}`,
          timezone: timezone.trim(), task_type: taskType, enabled });
      }}>
        {error && <p role="alert" className="rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700">{error}</p>}
        <fieldset className="space-y-4" disabled={busy}>
          <label className="block space-y-1.5 text-sm font-medium text-steel-700">任务名称
            <input className={field} value={name} onChange={event => setName(event.target.value)} maxLength={80} required />
          </label>
          <div className="grid gap-4 sm:grid-cols-2">
            <label className="block space-y-1.5 text-sm font-medium text-steel-700">执行专家
              <select className={field} disabled={Boolean(job)} value={expertId} onChange={event => setExpertId(event.target.value)} required>
                {!expertId && <option value="">选择专家</option>}
                {profiles.map(profile => <option key={profile.id} value={profile.id}>{profile.title}</option>)}
              </select>
            </label>
            <label className="block space-y-1.5 text-sm font-medium text-steel-700">任务类型
              <select className={field} value={taskType} onChange={event => setTaskType(event.target.value === 'text' ? 'text' : 'agent')}>
                <option value="agent">专家执行</option>
                <option value="text">固定提醒</option>
              </select>
            </label>
          </div>
          <label className="block space-y-1.5 text-sm font-medium text-steel-700">{taskType === 'text' ? '提醒内容' : '执行指令'}
            <textarea className={`${field} min-h-28 resize-y`} value={prompt} onChange={event => setPrompt(event.target.value)} required
              maxLength={MAX_QUERY_LENGTH} placeholder={taskType === 'text' ? '例如，检查昨天的异常告警。' : '例如，读取 inputs 中的数据，生成趋势图和统计摘要。'} />
          </label>
          {taskType === 'agent' && <p className="text-xs text-steel-500">创建后可从任务卡片打开专用工作空间，上传执行时要用的文件。</p>}
          <div className="grid gap-4 sm:grid-cols-2">
            <label className="block space-y-1.5 text-sm font-medium text-steel-700">触发方式
              <select className={field} value={kind} onChange={event => {
                const nextKind = event.target.value as ScheduleKind;
                setKind(nextKind);
                setValue(scheduleDefaults[nextKind]);
              }}>
                <option value="cron">按日历重复</option>
                <option value="interval">固定间隔</option>
                <option value="date">执行一次</option>
              </select>
            </label>
            <label className="block space-y-1.5 text-sm font-medium text-steel-700">时区
              <input className={field} list={timezoneListId} value={timezone} onChange={event => setTimezone(event.target.value)} maxLength={80} required />
              <datalist id={timezoneListId}><option value="Asia/Shanghai" /><option value="UTC" /></datalist>
            </label>
          </div>
          {kind === 'cron' ? <div className="space-y-2">
            <label className="block space-y-1.5 text-sm font-medium text-steel-700">Cron 表达式
              <input className={`${field} font-mono`} value={value} onChange={event => setValue(event.target.value)} maxLength={120} required />
            </label>
            <div className="flex flex-wrap gap-2">
              {[
                ['每天 09:00', '0 9 * * *'], ['工作日 09:00', '0 9 * * mon-fri'], ['周日 20:00', '0 20 * * sun'],
              ].map(([caption, rule]) => <Button key={rule} type="button" size="sm" variant={rule === value ? 'subtle' : 'secondary'}
                onClick={() => setValue(rule)}>{caption}</Button>)}
            </div>
          </div> : kind === 'interval' ? <label className="block space-y-1.5 text-sm font-medium text-steel-700">间隔秒数
            <input className={field} type="number" min={1} step={1} value={value} onChange={event => setValue(event.target.value)} required />
          </label> : <label className="block space-y-1.5 text-sm font-medium text-steel-700">运行时间
            <input className={field} type={explicitOffset ? 'text' : 'datetime-local'} step={1} value={value}
              onChange={event => setValue(event.target.value)} required />
          </label>}
          <label className="flex items-center gap-2 rounded-lg bg-steel-50 px-3 py-2.5 text-sm text-steel-700">
            <input type="checkbox" className="accent-brand-600" checked={enabled} onChange={event => setEnabled(event.target.checked)} /> 启用定时任务
          </label>
        </fieldset>
      </form>
    </WorkspaceResourceDrawer>
  );
}
