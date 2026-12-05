import { useEffect, useId, useState } from 'react';
import { Download, FileText } from 'lucide-react';
import { Button } from '@/components/ui/Button';
import { Spinner } from '@/components/ui/Spinner';
import {
  downloadAccountSkillFile, errorMessage, listAccountSkillFiles, readAccountSkillFile, saveAccountSkillFile,
  type WorkspaceAccountSkill, type WorkspaceSavedSkillFile, type WorkspaceSkillFile,
} from './api';
import { WorkspaceResourceDrawer } from './WorkspaceResourceDrawer';

interface FileDraft {
  file: WorkspaceSkillFile;
  content: string;
}

export function WorkspaceSkillEditor({ skill, initialPath = 'SKILL.md', onSaved, onClose }: {
  skill: Pick<WorkspaceAccountSkill, 'package_id' | 'title'>;
  initialPath?: string;
  onSaved: (result: WorkspaceSavedSkillFile) => void;
  onClose: () => void;
}) {
  const formId = useId();
  const packageId = skill.package_id;
  const [files, setFiles] = useState<string[] | null>(null);
  const [path, setPath] = useState(initialPath);
  const [drafts, setDrafts] = useState(new Map<string, FileDraft>());
  const [attempt, setAttempt] = useState(0);
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const current = drafts.get(path);
  const needsFile = files?.includes(path) && !current;
  const canSave = current && current.file.content !== null && current.content !== current.file.content;

  useEffect(() => {
    if (files) return;
    const request = new AbortController();
    void listAccountSkillFiles(packageId, request.signal).then(result => {
      if (request.signal.aborted) return;
      setFiles(result);
      setPath(selected => result.includes(selected) ? selected : 'SKILL.md');
    }).catch(err => {
      if (!request.signal.aborted) setError(errorMessage(err));
    });
    return () => request.abort();
  }, [attempt, files, packageId]);

  useEffect(() => {
    if (!needsFile) return;
    const request = new AbortController();
    void readAccountSkillFile(packageId, path, request.signal).then(file => {
      if (!request.signal.aborted) {
        setDrafts(previous => new Map(previous).set(path, { file, content: file.content ?? '' }));
      }
    }).catch(err => {
      if (!request.signal.aborted) setError(errorMessage(err));
    });
    return () => request.abort();
  }, [attempt, needsFile, packageId, path]);

  const select = (next: string) => {
    if (next === path) return;
    setError('');
    setNotice('');
    setPath(next);
  };

  const save = async () => {
    if (!current || !canSave || saving) return;
    setSaving(true);
    setError('');
    setNotice('');
    try {
      const result = await saveAccountSkillFile(packageId, path, current.content);
      setDrafts(previous => new Map(previous).set(path, { file: result.file, content: result.file.content ?? '' }));
      setNotice('文件已保存。');
      onSaved(result);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  return <WorkspaceResourceDrawer title="编辑技能" subtitle={skill.title} busy={saving} onClose={onClose} footer={<>
    {notice && <p role="status" className="mr-auto text-xs text-brand-700">{notice}</p>}
    <Button type="button" size="sm" variant="secondary" disabled={saving} onClick={onClose}>关闭</Button>
    {current?.file.content != null && <Button type="submit" form={formId} size="sm" loading={saving} disabled={!canSave}>保存文件</Button>}
  </>}>
    <div className="space-y-4">
      {files && <section aria-label="技能包文件" className="overflow-hidden rounded-xl border border-steel-200">
        <h4 className="border-b border-steel-200 bg-steel-50 px-3 py-2 text-xs font-semibold text-steel-800">技能包文件</h4>
        <ul className="max-h-52 divide-y divide-steel-100 overflow-y-auto">
          {files.map(filePath => {
            const entry = drafts.get(filePath);
            const modified = entry && entry.file.content !== null && entry.file.content !== entry.content;
            return <li key={filePath}>
              <button type="button" aria-current={path === filePath} disabled={saving} onClick={() => select(filePath)}
                className="flex w-full items-center gap-2 px-3 py-2 text-left text-xs text-steel-700 hover:bg-steel-50 focus-visible:outline-brand-500 aria-[current=true]:bg-brand-50 aria-[current=true]:text-brand-800">
                <FileText size={14} className="shrink-0" aria-hidden="true" />
                <code className="min-w-0 flex-1 break-all">{filePath}</code>
                {modified && <span className="shrink-0 text-brand-700">未保存</span>}
              </button>
            </li>;
          })}
        </ul>
      </section>}
      {error && <div role="alert" className="rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700">
        <p>{error}</p>
        {!current && <Button type="button" size="sm" variant="secondary" className="mt-2"
          onClick={() => { setError(''); setAttempt(value => value + 1); }}>重试</Button>}
      </div>}
      {!current ? !error && <div className="grid h-28 place-items-center"><Spinner className="h-5 w-5" label="加载技能文件" /></div>
        : current.file.content === null ? <div className="space-y-2 rounded-xl border border-steel-200 p-3">
          <code className="break-all text-sm text-steel-900">{path}</code>
          <p className="text-xs text-steel-600">二进制和其他编码的文件可下载后查看。</p>
          <Button type="button" size="sm" variant="secondary" onClick={() => {
            setError('');
            void downloadAccountSkillFile(packageId, path).catch(err => setError(errorMessage(err)));
          }}><Download size={14} aria-hidden="true" /> 下载文件</Button>
        </div> : <form id={formId} className="space-y-2" onSubmit={event => { event.preventDefault(); void save(); }}>
          <label htmlFor={`${formId}-content`} className="block break-all font-mono text-sm font-semibold text-steel-900">{path}</label>
          {path === 'SKILL.md' && <p className="text-xs text-steel-600">请保留 YAML 中的 <code>name</code>。</p>}
          <textarea id={`${formId}-content`} value={current.content} disabled={saving} rows={16} spellCheck={false}
            onChange={event => {
              const content = event.target.value;
              setNotice('');
              setDrafts(previous => new Map(previous).set(path, { ...current, content }));
            }}
            className="w-full resize-y rounded-xl border border-steel-200 bg-white px-3 py-2 font-mono text-sm leading-6 text-steel-900 focus:border-brand-500 focus:outline-none disabled:bg-steel-50" />
        </form>}
    </div>
  </WorkspaceResourceDrawer>;
}
