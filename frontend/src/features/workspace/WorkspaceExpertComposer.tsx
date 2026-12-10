import { useState, type ReactNode } from 'react';
import { ChevronRight, Plus, Trash2 } from 'lucide-react';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import type { WorkspaceExpertWorkspace } from './api';
import { WorkspaceExpertKnowledge } from './knowledge/WorkspaceExpertKnowledge';
import { WorkspaceExpertResourcePicker, type ExpertResourceKind } from './WorkspaceExpertResourcePicker';
import { WorkspaceSkillEditor } from './WorkspaceSkillEditor';

const EMPTY_KNOWLEDGE: string[] = [];
export const EMPTY_EXPERT_WORKSPACE: WorkspaceExpertWorkspace = { action_guide: '', skills: [], subagents: [], knowledge_base_ids: EMPTY_KNOWLEDGE };

export function WorkspaceExpertComposer({ prompt, workspace, executes, section, onPrompt, onChange }: {
  prompt: string;
  workspace: WorkspaceExpertWorkspace;
  executes: boolean;
  section?: ExpertResourceKind | 'knowledge';
  onPrompt?: (value: string) => void;
  onChange?: (value: WorkspaceExpertWorkspace) => void;
}) {
  const [picker, setPicker] = useState<ExpertResourceKind | null>(null);
  const [editing, setEditing] = useState<{ packageId: string; path: string } | null>(null);
  const skills = workspace.skills ?? [];
  const { subagents } = workspace;
  const knowledgeIds = workspace.knowledge_base_ids ?? EMPTY_KNOWLEDGE;
  const editedSkill = editing && skills.find(item => item.package_id === editing.packageId);

  return <div className="space-y-5">
    {!section && <section className="space-y-2" aria-label="提示词文件">
      <h4 className="text-sm font-semibold text-steel-900">提示词文件</h4>
      <div className="divide-y divide-steel-200 overflow-hidden rounded-xl border border-steel-200">
        <ExpertFileRow title="灵魂设定" path="SOUL.md" content={prompt} maxLength={10000} onEdit={onPrompt} />
        <ExpertFileRow title="行动指南" path="AGENTS.md" content={workspace.action_guide} maxLength={20000}
          onEdit={onChange && (value => onChange({ ...workspace, action_guide: value }))} />
      </div>
    </section>}
    {(!section || section === 'skills') && <section className="space-y-2" aria-label="技能列表">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 className="text-sm font-semibold text-steel-900">技能列表（{skills.length}）</h4>
        {onChange && <Button type="button" size="sm" variant="ghost" disabled={skills.length >= 32} onClick={() => setPicker('skills')}>
          <Plus size={14} aria-hidden="true" /> 添加技能
        </Button>}
      </div>
      {skills.length ? <div className="divide-y divide-steel-200 overflow-hidden rounded-xl border border-steel-200">
        {skills.map(item => {
          const packageId = item.package_id;
          const editPackage = packageId && onChange;
          const assets = item.file_paths ?? Object.keys(item.files ?? {}).sort();
          const paths = editPackage ? ['SKILL.md', ...assets] : assets;
          return <ExpertFileRow key={item.id} title={item.title} path={`skills/${item.id}/${editPackage ? '' : 'SKILL.md'}`}
            content={editPackage ? undefined : item.content} note={item.reference_reason} onEdit={!packageId && onChange ? (content => onChange({
              ...workspace, skills: skills.map(file => file.id === item.id ? { ...file, content } : file),
            })) : undefined} onRemove={onChange && (() => onChange({ ...workspace, skills: skills.filter(file => file.id !== item.id) }))}>
            {editPackage && <p className="text-xs text-steel-500">保存后的文件会在引用此技能的专家下次运行时生效。</p>}
            {paths.length > 0 && <ul aria-label="技能包文件" className="divide-y divide-steel-100 rounded-lg border border-steel-200 text-xs text-steel-700">
              {paths.map(path => <li key={path} className="flex items-center justify-between gap-2 px-2.5 py-1">
                <code className="min-w-0 break-all">{path}</code>
                {editPackage && <Button type="button" size="sm" variant="ghost" aria-label={`编辑 ${path}`}
                  className="shrink-0 text-brand-700" onClick={() => setEditing({ packageId, path })}>编辑</Button>}
              </li>)}
            </ul>}
          </ExpertFileRow>;
        })}
      </div> : <p className="rounded-lg border border-dashed border-steel-200 px-3 py-2 text-xs text-steel-500">
        此专家暂未添加技能。
      </p>}
    </section>}
    {(!section || section === 'subagents') && <section className="space-y-2" aria-label="子智能体列表">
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
          {onChange ? <label className="mt-2 flex items-center gap-2 text-xs text-steel-700">
            <input type="checkbox" checked={executes && item.executes} disabled={!executes} className="accent-brand-600"
              onChange={event => onChange({
                ...workspace, subagents: subagents.map(file => file.id === item.id ? { ...file, executes: event.target.checked } : file),
              })} />
            允许子智能体在此专家的沙箱执行命令和写文件
          </label> : <p className="text-xs text-steel-600">
            {executes && item.executes ? '沙箱允许执行命令和写入文件' : '沙箱只读'}
          </p>}
        </ExpertFileRow>)}
      </div> : <p className="rounded-lg border border-dashed border-steel-200 px-3 py-2 text-xs text-steel-500">此专家暂未添加子智能体。</p>}
    </section>}
    {(section === 'knowledge' || (!section && (onChange || knowledgeIds.length > 0))) && <WorkspaceExpertKnowledge ids={knowledgeIds}
      onChange={onChange && (knowledge_base_ids => onChange({ ...workspace, knowledge_base_ids }))} />}
    {picker && onChange && <WorkspaceExpertResourcePicker kind={picker}
      selected={(picker === 'skills' ? skills : subagents).map(file => file.id)} onClose={() => setPicker(null)}
      onPick={file => 'executes' in file
        ? onChange({ ...workspace, subagents: [...subagents, file] })
        : onChange({ ...workspace, skills: [...skills, file] })} />}
    {editing && editedSkill?.package_id && onChange && <WorkspaceSkillEditor key={editing.packageId}
      skill={{ package_id: editing.packageId, title: editedSkill.title }} initialPath={editing.path} onClose={() => setEditing(null)}
      onSaved={({ file, skill }) => {
        const content = file.content;
        if (file.path === 'SKILL.md' && content !== null) onChange({
          ...workspace, skills: skills.map(item => item.package_id === skill.package_id
            ? { ...item, content, title: skill.title } : item),
        });
      }} />}
  </div>;
}

function ExpertFileRow({ title, path, content, maxLength, note, onEdit, onRemove, children }: {
  title: string;
  path: string;
  content?: string;
  maxLength?: number;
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
        {content !== undefined && <span className="shrink-0 text-brand-700">{onEdit ? '编辑' : '查看'}</span>}
      </summary>
      <div className="space-y-2 border-t border-steel-200 bg-white p-3">
        {note && <p className="text-xs text-steel-500">{note}</p>}
        {content !== undefined && (onEdit
          ? <textarea aria-label={path} value={content} maxLength={maxLength} rows={6} spellCheck={false}
            onChange={event => onEdit(event.target.value)}
            className="w-full resize-y rounded-lg border border-steel-200 bg-white px-2.5 py-2 font-mono text-xs leading-5 text-steel-800 focus:border-brand-500 focus:outline-none" />
          : <pre aria-label={path} role="region" tabIndex={0}
            className="max-h-64 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-steel-50 px-2.5 py-2 font-mono text-xs leading-5 text-steel-800 focus-visible:outline-brand-500">{content}</pre>)}
        {children}
      </div>
    </details>
    {onRemove && <Button type="button" size="icon" variant="ghost" className="absolute right-1 top-0.5 h-8 w-8 text-rose-700"
      aria-label={`移除 ${title}`} title={`移除 ${title}`} onClick={onRemove}><Trash2 size={15} aria-hidden="true" /></Button>}
  </div>;
}
