import { useId, useState } from 'react';
import { Button } from '@/components/ui/Button';
import type { WorkspaceExpert, WorkspaceExpertProfile, WorkspaceExpertProfileDefinition } from './api';
import { EMPTY_EXPERT_WORKSPACE, WorkspaceExpertComposer } from './WorkspaceExpertComposer';
import { WorkspaceResourceDrawer } from './WorkspaceResourceDrawer';

const inputClass = 'w-full rounded-lg border border-steel-200 bg-white px-2.5 py-2 text-sm font-normal focus:border-brand-500 focus:outline-none disabled:bg-steel-50';

export function WorkspaceExpertEditor({ expert, profile = false, profiles = [], busy, error, onSave, onClose, onRemove }: {
  expert?: WorkspaceExpert | WorkspaceExpertProfile;
  profile?: boolean;
  profiles?: Pick<WorkspaceExpertProfile, 'id' | 'title'>[];
  busy: boolean;
  error: string;
  onSave: (values: WorkspaceExpertProfileDefinition) => void;
  onClose: () => void;
  onRemove?: () => void;
}) {
  const formId = useId();
  const [removing, setRemoving] = useState(false);
  const [values, setValues] = useState<WorkspaceExpertProfileDefinition>({
    title: expert?.title ?? '', description: expert?.description ?? '', prompt: expert?.prompt ?? '', executes: expert?.executes ?? false,
    ...(profile && {
      welcome_message: expert?.welcome_message ?? '',
      workspace: (expert && 'workspace' in expert ? expert.workspace : null)
        ?? (expert ? EMPTY_EXPERT_WORKSPACE : { ...EMPTY_EXPERT_WORKSPACE, skills: [] }),
    }),
  });
  const canSave = [values.title, values.description, values.prompt].every(value => value.trim());
  return (
    <WorkspaceResourceDrawer title={expert ? '编辑专家' : profile ? '新建专家' : '添加专家'} subtitle={expert?.title} onClose={onClose}
      busy={busy} footer={<>
        {onRemove && !removing && <Button type="button" size="sm" variant="ghost" className="mr-auto text-rose-700" disabled={busy} onClick={() => setRemoving(true)}>移除专家</Button>}
        <Button type="button" size="sm" variant="secondary" disabled={busy} onClick={removing ? () => setRemoving(false) : onClose}>取消</Button>
        {removing
          ? <Button type="button" size="sm" variant="danger" loading={busy} onClick={onRemove}>确认移除</Button>
          : <Button type="submit" form={formId} size="sm" loading={busy} disabled={!canSave}>保存专家</Button>}
      </>}>
      {removing ? <p className="mb-4 rounded-xl border border-rose-200 bg-rose-50 p-3 text-sm leading-6 text-rose-800">
        {profile ? '移除后专家将从我的专家和市场下架。已有对话仍可在历史工作中打开。' : '确认从当前工作空间移除这位协作专家。'}
      </p> : <form id={formId} className="space-y-4" onSubmit={event => { event.preventDefault(); if (!busy && canSave) onSave(values); }}>
        <fieldset disabled={busy} className="space-y-4">
          <label className="block space-y-1.5 text-xs font-medium">
            <span>专家名称</span>
            <input required maxLength={80} value={values.title} className={inputClass}
              onChange={event => setValues(current => ({ ...current, title: event.target.value }))} />
          </label>
          <label className="block space-y-1.5 text-xs font-medium">
            <span>专长描述</span>
            <input required maxLength={512} value={values.description} className={inputClass}
              onChange={event => setValues(current => ({ ...current, description: event.target.value }))} />
          </label>
          {!profile && <label className="block space-y-1.5 text-xs font-medium">
            <span>专家指令</span>
            <textarea required maxLength={10000} rows={7} value={values.prompt} className={inputClass}
              onChange={event => setValues(current => ({ ...current, prompt: event.target.value }))} />
          </label>}
          {profile && <label className="block space-y-1.5 text-xs font-medium">
            <span>欢迎语</span>
            <textarea maxLength={512} rows={2} value={values.welcome_message} className={inputClass}
              onChange={event => setValues(current => ({ ...current, welcome_message: event.target.value }))} />
          </label>}
          <label className="flex items-center gap-2 rounded-xl border border-steel-200 bg-steel-50/80 p-3 text-xs">
            <input type="checkbox" checked={values.executes} className="accent-brand-600"
              onChange={event => setValues(current => ({ ...current, executes: event.target.checked }))} />
            允许在此工作空间的沙箱中执行命令和写入文件
          </label>
          {profile && <WorkspaceExpertComposer prompt={values.prompt} workspace={values.workspace ?? EMPTY_EXPERT_WORKSPACE}
            profiles={profiles} executes={values.executes}
            onPrompt={prompt => setValues(current => ({ ...current, prompt }))}
            onChange={workspace => setValues(current => ({ ...current, workspace }))} />}
        </fieldset>
      </form>}
      {error && <p role="alert" className="mt-4 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">{error}</p>}
    </WorkspaceResourceDrawer>
  );
}
