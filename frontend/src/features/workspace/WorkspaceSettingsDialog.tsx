import { useEffect, useId, useRef, useState } from 'react';
import { Settings2, X } from 'lucide-react';
import { Button } from '@/components/ui/Button';
import { IconButton } from '@/components/ui/IconButton';
import { Spinner } from '@/components/ui/Spinner';
import { errorMessage, saveCollaboration, type WorkspaceCollaborationSettings, type WorkspaceMode } from './api';
import { useWorkspaceCatalog } from './useWorkspaceCatalog';

const MODES: { id: WorkspaceMode; title: string; description: string }[] = [
  { id: 'auto', title: '自动', description: '简单任务直接处理，复杂任务按需派工。' },
  { id: 'solo', title: '独立执行', description: '由工作空间智能体独立完成。' },
  { id: 'team', title: '专家协作', description: '先派给专家，再由协调者汇总和交付。' },
];

export function WorkspaceSettingsDialog({ spaceId, title, active, direct = false, onClose, onSaved }: {
  spaceId: string;
  title: string;
  active: boolean;
  direct?: boolean;
  onClose: () => void;
  onSaved: () => void;
}) {
  const titleId = useId();
  const dialog = useRef<HTMLDialogElement>(null);
  const { catalog, loadError, retry } = useWorkspaceCatalog(spaceId);
  const [draft, setDraft] = useState<WorkspaceCollaborationSettings | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const settings = draft ?? catalog?.settings;
  const needsExpert = !direct && settings?.mode === 'team' && settings.expert_ids.length === 0;

  useEffect(() => {
    const node = dialog.current;
    node?.showModal();
    return () => node?.close();
  }, []);

  const change = (patch: Partial<WorkspaceCollaborationSettings>) => {
    if (settings) setDraft({ ...settings, ...patch });
  };

  const save = async () => {
    if (!settings || active || saving || needsExpert) return;
    setSaving(true);
    setError('');
    try {
      await saveCollaboration(spaceId, settings);
      onSaved();
      onClose();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  return (
    <dialog ref={dialog} aria-labelledby={titleId} onCancel={event => { event.preventDefault(); if (!saving) onClose(); }}
      className="m-auto w-[calc(100%-24px)] max-w-xl overflow-hidden rounded-2xl border border-steel-200 bg-white p-0 text-steel-800 shadow-2xl backdrop:bg-steel-900/45">
      <div className="flex max-h-[86dvh] flex-col">
        <header className="flex items-center gap-3 border-b border-steel-100 bg-gradient-to-r from-brand-50/80 to-white px-4 py-3 sm:px-5">
          <span className="rounded-xl bg-brand-100 p-2.5 text-brand-700"><Settings2 size={18} aria-hidden="true" /></span>
          <div className="min-w-0 flex-1">
            <h2 id={titleId} className="text-sm font-semibold">{direct ? '空间设置' : '协作设置'}</h2>
            <p title={title} className="mt-0.5 truncate text-xs text-steel-500">{title}</p>
          </div>
          <IconButton type="button" title="关闭协作设置" disabled={saving} onClick={onClose}><X size={17} /></IconButton>
        </header>
        <div className="min-h-0 space-y-4 overflow-y-auto px-4 py-4 sm:px-5">
          {settings ? (
            <>
              {!direct && <fieldset disabled={active || saving}>
                <legend className="mb-2 text-xs font-semibold">执行方式</legend>
                <div className="grid gap-2 sm:grid-cols-3">
                  {MODES.map(mode => <label key={mode.id}
                    className="flex items-start gap-2 rounded-xl border border-steel-200 p-2.5 text-xs has-[:checked]:border-brand-200 has-[:checked]:bg-brand-50/60 has-[:enabled]:cursor-pointer">
                    <input type="radio" name="workspace-mode" checked={settings.mode === mode.id}
                      onChange={() => change({ mode: mode.id })} className="mt-0.5 shrink-0 accent-brand-600" />
                    <span><span className="block font-medium">{mode.title}</span><span className="mt-1 block leading-5 text-steel-600">{mode.description}</span></span>
                  </label>)}
                </div>
                {needsExpert && <p className="mt-2 text-xs text-steel-600">请先在「我的团队」启用至少一位专家。</p>}
              </fieldset>}
              <label className="block text-xs font-semibold">
                <span className="mb-2 block">空间说明</span>
                <textarea value={settings.instructions} maxLength={4000} rows={4} disabled={active || saving}
                  onChange={event => change({ instructions: event.target.value })}
                  placeholder="每份报告写明采样频率、单位和缺失值处理方式。"
                  className="w-full resize-y rounded-xl border border-steel-200 bg-white px-3 py-2 text-xs font-normal leading-5 focus:border-brand-500 focus:outline-none disabled:bg-steel-50" />
              </label>
            </>
          ) : !loadError && <div className="grid h-24 place-items-center"><Spinner className="h-5 w-5" label="加载协作设置" /></div>}
          {(loadError || error) && <div role="alert" className="space-y-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
            <p>{error || loadError}</p>
            {loadError && <Button type="button" variant="secondary" size="sm" onClick={retry}>重试</Button>}
          </div>}
        </div>
        <footer className="flex flex-wrap items-center justify-end gap-2 border-t border-steel-100 px-4 py-3 sm:px-5">
          {active && <p className="mr-auto text-xs text-steel-500">任务结束后可修改设置。</p>}
          <Button type="button" size="sm" variant="secondary" disabled={saving} onClick={onClose}>关闭</Button>
          <Button type="button" size="sm" loading={saving} onClick={() => void save()}
            disabled={active || !settings || needsExpert}>保存设置</Button>
        </footer>
      </div>
    </dialog>
  );
}
