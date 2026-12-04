import { useState, type ReactNode } from 'react';
import { ChevronRight, Plus, Trash2 } from 'lucide-react';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import type { WorkspaceExpertProfile, WorkspaceExpertWorkspace } from './api';
import { WorkspaceExpertResourcePicker, type ExpertResourceKind } from './WorkspaceExpertResourcePicker';

export const EMPTY_EXPERT_WORKSPACE: WorkspaceExpertWorkspace = { action_guide: '', skills: null, subagents: [] };

export function WorkspaceExpertComposer({ prompt, workspace, profiles, executes, section, onPrompt, onChange }: {
  prompt: string;
  workspace: WorkspaceExpertWorkspace;
  profiles: Pick<WorkspaceExpertProfile, 'id' | 'title'>[];
  executes: boolean;
  section?: ExpertResourceKind;
  onPrompt?: (value: string) => void;
  onChange?: (value: WorkspaceExpertWorkspace) => void;
}) {
  const [picker, setPicker] = useState<ExpertResourceKind | null>(null);
  const skills = workspace.skills ?? [];
  const { subagents } = workspace;

  return <div className="space-y-5">
    {!section && <section className="space-y-2" aria-label="提示词文件">
      <h4 className="text-sm font-semibold text-steel-900">提示词文件</h4>
      <div className="divide-y divide-steel-200 overflow-hidden rounded-xl border border-steel-200">
        <ExpertFileRow title="灵魂设定" path="SOUL.md" content={prompt} maxLength={10000} onEdit={onPrompt} />
        <ExpertFileRow title="行动指南" path="AGENTS.md" content={workspace.action_guide} maxLength={20000}
          onEdit={onChange && (value => onChange({ ...workspace, action_guide: value }))} />
      </div>
    </section>}
    {section !== 'subagents' && <section className="space-y-2" aria-label="技能列表">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 className="text-sm font-semibold text-steel-900">技能列表（{skills.length}）</h4>
        {onChange && <Button type="button" size="sm" variant="ghost" disabled={skills.length >= 32} onClick={() => setPicker('skills')}>
          <Plus size={14} aria-hidden="true" /> 添加技能
        </Button>}
      </div>
      {skills.length ? <div className="divide-y divide-steel-200 overflow-hidden rounded-xl border border-steel-200">
        {skills.map(item => <ExpertFileRow key={item.id} title={item.title} path={`skills/${item.id}/SKILL.md`} content={item.content}
          maxLength={48 * 1024} note={item.reference_reason} onEdit={onChange && (content => onChange({
            ...workspace, skills: skills.map(file => file.id === item.id ? { ...file, content } : file),
          }))} onRemove={onChange && (() => onChange({ ...workspace, skills: skills.filter(file => file.id !== item.id) }))}>
          {item.files && Object.keys(item.files).length > 0 && <ul aria-label="技能配套文件" className="space-y-1 text-xs text-steel-600">
            {Object.keys(item.files).sort().map(path => <li key={path} className="break-all"><code>{path}</code></li>)}
          </ul>}
        </ExpertFileRow>)}
      </div> : <p className="rounded-lg border border-dashed border-steel-200 px-3 py-2 text-xs text-steel-500">
        {workspace.skills === null ? '技能按对话的工作空间设置加载。' : '此专家暂未添加技能。'}
      </p>}
    </section>}
    {section !== 'skills' && <section className="space-y-2" aria-label="子智能体列表">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 className="text-sm font-semibold text-steel-900">子智能体列表（{subagents.length}）</h4>
        {onChange && <Button type="button" size="sm" variant="ghost" disabled={subagents.length >= 12} onClick={() => setPicker('subagents')}>
          <Plus size={14} aria-hidden="true" /> 添加子智能体
        </Button>}
      </div>
      {subagents.length ? <div className="divide-y divide-steel-200 overflow-hidden rounded-xl border border-steel-200">
        {subagents.map(item => <ExpertFileRow key={item.id} title={item.title} path={`agents/${item.id}.md`} content={item.content} maxLength={32000}
          onEdit={onChange && (content => onChange({
            ...workspace, subagents: subagents.map(file => file.id === item.id ? { ...file, content } : file),
          }))} onRemove={onChange && (() => onChange({ ...workspace, subagents: subagents.filter(file => file.id !== item.id) }))}>
          <label className="mt-2 flex items-center gap-2 text-xs text-steel-700">
            <input type="checkbox" checked={executes && item.executes} disabled={!onChange || !executes} className="accent-brand-600"
              onChange={event => onChange?.({
                ...workspace, subagents: subagents.map(file => file.id === item.id ? { ...file, executes: event.target.checked } : file),
              })} />
            允许子智能体在此专家的沙箱执行命令和写文件
          </label>
        </ExpertFileRow>)}
      </div> : <p className="rounded-lg border border-dashed border-steel-200 px-3 py-2 text-xs text-steel-500">此专家暂未添加子智能体。</p>}
    </section>}
    {picker && onChange && <WorkspaceExpertResourcePicker kind={picker} profiles={profiles}
      selected={(picker === 'skills' ? skills : subagents).map(file => file.id)} onClose={() => setPicker(null)}
      onPick={file => 'executes' in file
        ? onChange({ ...workspace, subagents: [...subagents, file] })
        : onChange({ ...workspace, skills: [...skills, file] })} />}
  </div>;
}

function ExpertFileRow({ title, path, content, maxLength, note, onEdit, onRemove, children }: {
  title: string;
  path: string;
  content: string;
  maxLength: number;
  note?: string;
  onEdit?: (value: string) => void;
  onRemove?: () => void;
  children?: ReactNode;
}) {
  return <div className="relative bg-steel-50/70">
    <details className="group">
      <summary className={`flex cursor-pointer list-none items-center gap-2 px-3 py-2.5 text-xs text-steel-700 hover:bg-steel-100 focus-visible:outline-brand-500 [&::-webkit-details-marker]:hidden ${onRemove ? 'pr-12' : ''}`}>
        <ChevronRight size={14} className="shrink-0 transition-transform group-open:rotate-90" aria-hidden="true" />
        <span className="min-w-0 flex-1 break-words">
          <span className="font-semibold text-steel-900">{title}</span>
          <code className="ml-2 break-all text-[11px] text-steel-500">{path}</code>
        </span>
        {note && <Badge className="shrink-0">仅参考</Badge>}
        <span className="shrink-0 text-brand-700">{onEdit ? '编辑' : '查看'}</span>
      </summary>
      <div className="space-y-2 border-t border-steel-200 bg-white p-3">
        {note && <p className="text-xs text-steel-500">{note}</p>}
        <textarea aria-label={path} value={content} readOnly={!onEdit} maxLength={maxLength} rows={6} spellCheck={false}
          onChange={event => onEdit?.(event.target.value)}
          className="w-full resize-y rounded-lg border border-steel-200 bg-white px-2.5 py-2 font-mono text-xs leading-5 text-steel-800 focus:border-brand-500 focus:outline-none" />
        {children}
      </div>
    </details>
    {onRemove && <Button type="button" size="icon" variant="ghost" className="absolute right-1 top-0.5 h-8 w-8 text-rose-700"
      aria-label={`移除 ${title}`} title={`移除 ${title}`} onClick={onRemove}><Trash2 size={15} aria-hidden="true" /></Button>}
  </div>;
}
