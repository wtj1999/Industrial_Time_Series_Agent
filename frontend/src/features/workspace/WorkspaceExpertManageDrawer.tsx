import { useState } from 'react';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import type { WorkspaceExpertProfile, WorkspaceExpertSettings } from './api';
import { EMPTY_EXPERT_WORKSPACE, WorkspaceExpertComposer } from './WorkspaceExpertComposer';
import { WorkspaceResourceDrawer } from './WorkspaceResourceDrawer';

export const EXPERT_SETTINGS_LABELS = { skills: '技能', subagents: '子智能体', knowledge: '知识库', tools: '工具' } as const;
export type ExpertSettingsSection = keyof typeof EXPERT_SETTINGS_LABELS;

export function WorkspaceExpertManageDrawer({ profile, section, busy, error, onClose, onSave }: {
  profile: WorkspaceExpertProfile;
  section: ExpertSettingsSection;
  busy: boolean;
  error: string;
  onClose: () => void;
  onSave: (settings: WorkspaceExpertSettings) => void;
}) {
  const [workspace, setWorkspace] = useState(profile.workspace ?? EMPTY_EXPERT_WORKSPACE);
  const [disabledTools, setDisabledTools] = useState(profile.tools_disabled ?? []);
  const tools = profile.tools ?? [];
  const categories = [...new Set(tools.map(tool => tool.category))];
  const save = () => {
    if (section === 'tools') onSave({ tools_disabled: disabledTools });
    else if (section === 'skills') onSave({ workspace: { skills: workspace.skills } });
    else if (section === 'knowledge') onSave({ workspace: { knowledge_base_ids: workspace.knowledge_base_ids ?? [] } });
    else onSave({ workspace: { subagents: workspace.subagents } });
  };

  return <WorkspaceResourceDrawer title={`管理${EXPERT_SETTINGS_LABELS[section]}`} subtitle={profile.title}
    busy={busy} onClose={onClose} footer={<>
      <Button type="button" size="sm" variant="secondary" disabled={busy} onClick={onClose}>取消</Button>
      <Button type="button" size="sm" loading={busy} onClick={save}>保存</Button>
    </>}>
    {section !== 'tools' ? <WorkspaceExpertComposer section={section} prompt={profile.prompt}
      workspace={workspace} executes={profile.executes} onChange={busy ? undefined : setWorkspace} /> :
      <div className="space-y-5">
        <p className="text-xs leading-5 text-steel-600">关闭后，专家在下一轮任务中无法调用该工具。必需工具由系统管理。</p>
        {categories.map(category => <section key={category} aria-label={category} className="space-y-2">
          <h3 className="text-sm font-semibold text-steel-900">{category}</h3>
          <div className="grid gap-2 sm:grid-cols-2">
            {tools.filter(tool => tool.category === category).map(tool => {
              const checked = !tool.reason && (tool.configurable ? !disabledTools.includes(tool.name) : tool.enabled);
              return <label key={tool.name}
                className="flex items-center gap-3 rounded-xl border border-steel-200 bg-steel-50/60 px-3 py-2.5">
                <span className="min-w-0 flex-1">
                  <span className="block text-sm font-medium text-steel-900">{tool.label}</span>
                  <code className="break-all text-[11px] text-steel-500">{tool.name}</code>
                  {tool.reason && <span className="block text-[11px] text-steel-500">{tool.reason}</span>}
                </span>
                {!tool.configurable && !tool.reason && <Badge>必需</Badge>}
                <input type="checkbox" role="switch" aria-label={tool.label} checked={checked}
                  disabled={busy || !tool.configurable || !!tool.reason}
                  onChange={event => {
                    const enabled = event.target.checked;
                    setDisabledTools(current => enabled ? current.filter(name => name !== tool.name) : [...current, tool.name]);
                  }}
                  className="relative h-5 w-9 shrink-0 cursor-pointer appearance-none rounded-full bg-steel-300 transition-colors checked:bg-brand-600 disabled:cursor-not-allowed disabled:opacity-50 before:absolute before:left-0.5 before:top-0.5 before:h-4 before:w-4 before:rounded-full before:bg-white before:shadow-sm before:transition-transform before:content-[''] checked:before:translate-x-4" />
              </label>;
            })}
          </div>
        </section>)}
      </div>}
    {error && <p role="alert" className="mt-3 text-xs text-rose-700">{error}</p>}
  </WorkspaceResourceDrawer>;
}
