import { useEffect, useId, useState } from 'react';
import { Button } from '@/components/ui/Button';
import { Spinner } from '@/components/ui/Spinner';
import {
  errorMessage, readExpertTemplate, type ExpertTemplateKind, type WorkspaceExpertInstall,
  type WorkspaceExpertTemplate, type WorkspaceExpertTemplateDetail, type WorkspaceExpertWorkspace,
} from './api';
import { EMPTY_EXPERT_WORKSPACE, WorkspaceExpertComposer } from './WorkspaceExpertComposer';
import { WorkspaceResourceDrawer } from './WorkspaceResourceDrawer';

export function WorkspaceExpertTemplateDrawer({ kind, template, installed, busy, error, onInstall, onClose }: {
  kind: ExpertTemplateKind;
  template: WorkspaceExpertTemplate;
  installed: boolean;
  busy: boolean;
  error: string;
  onInstall: (values?: WorkspaceExpertInstall) => void;
  onClose: () => void;
}) {
  const [details, setDetails] = useState<WorkspaceExpertTemplateDetail | null>(null);
  const [loadError, setLoadError] = useState('');
  const [attempt, setAttempt] = useState(0);
  const [title, setTitle] = useState(template.title);
  const [executes, setExecutes] = useState(false);
  const [prompt, setPrompt] = useState('');
  const [workspace, setWorkspace] = useState<WorkspaceExpertWorkspace>(EMPTY_EXPERT_WORKSPACE);
  const formId = useId();
  const canCustomize = kind === 'market' && !installed;

  useEffect(() => {
    const controller = new AbortController();
    setLoadError('');
    void readExpertTemplate(kind, template.id, controller.signal).then(result => {
      if (!controller.signal.aborted) {
        setDetails(result);
        setPrompt(result.prompt);
        setWorkspace(result.workspace ?? EMPTY_EXPERT_WORKSPACE);
      }
    }).catch(err => {
      if (!controller.signal.aborted) setLoadError(errorMessage(err));
    });
    return () => controller.abort();
  }, [kind, template.id, attempt]);

  const configuration = details && <>
    {kind === 'builtin' && <p className="text-xs text-steel-600">
      {details.executes ? '沙箱允许执行命令和写入文件' : '沙箱只读'}
    </p>}
    {details.welcome_message && <p className="rounded-xl bg-brand-50 px-3 py-2.5 text-sm text-brand-800">{details.welcome_message}</p>}
    <WorkspaceExpertComposer prompt={prompt} workspace={workspace}
      executes={kind === 'builtin' ? details.executes : executes}
      onPrompt={canCustomize ? setPrompt : undefined} onChange={canCustomize ? setWorkspace : undefined} />
  </>;

  return (
    <WorkspaceResourceDrawer title={template.title} subtitle={template.publisher ? `${template.publisher} 发布` : '内置专家模板'} busy={busy}
      onClose={onClose} footer={<>
        <Button type="button" size="sm" variant="secondary" disabled={busy} onClick={onClose}>{canCustomize ? '取消' : '关闭'}</Button>
        {!installed && (canCustomize
          ? <Button type="submit" size="sm" form={formId} loading={busy}
            disabled={!details || !title.trim() || !prompt.trim()}>创建专家</Button>
          : <Button type="button" size="sm" loading={busy} disabled={!details} onClick={() => onInstall()}>创建到我的专家</Button>)}
      </>}>
      <p className="mb-4 text-sm leading-6 text-steel-600">{template.description}</p>
      {!details && !loadError && <div className="grid h-24 place-items-center"><Spinner className="h-5 w-5" label="加载专家配置" /></div>}
      {canCustomize && details ? <form id={formId} onSubmit={event => {
        event.preventDefault();
        if (!busy && title.trim() && prompt.trim()) onInstall({ title: title.trim(), executes, prompt, workspace });
      }}>
        <fieldset disabled={busy} className="space-y-4">
          <label className="block space-y-1.5 text-xs font-medium text-steel-800">
            <span>专家名称</span>
            <input required maxLength={80} value={title} onChange={event => setTitle(event.target.value)}
              className="w-full rounded-lg border border-steel-200 bg-white px-3 py-2 text-sm focus:border-brand-500 focus:outline-none" />
          </label>
          <label className="flex items-center gap-2 rounded-xl border border-steel-200 bg-steel-50/80 p-3 text-xs">
            <input type="checkbox" checked={executes} onChange={event => setExecutes(event.target.checked)} className="accent-brand-600" />
            允许在对话沙箱执行命令和写入文件
          </label>
          {configuration}
        </fieldset>
      </form> : configuration && <div className="space-y-4">{configuration}</div>}
      {(loadError || error) && <div role="alert" className="mt-3 flex items-center gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
        {loadError || error}
        {loadError && <Button type="button" size="sm" variant="secondary" onClick={() => setAttempt(value => value + 1)}>重试</Button>}
      </div>}
    </WorkspaceResourceDrawer>
  );
}
