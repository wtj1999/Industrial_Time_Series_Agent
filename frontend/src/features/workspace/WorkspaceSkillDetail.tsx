import { useEffect, useState, type ReactNode } from 'react';
import { Download, FileText } from 'lucide-react';
import { Markdown } from '@/components/chat/Markdown';
import { Button } from '@/components/ui/Button';
import { Spinner } from '@/components/ui/Spinner';
import { downloadSkillPackage, errorMessage, readSkill, type WorkspaceSkill, type WorkspaceSkillDetail as SkillDetail, type WorkspaceSkillLocation } from './api';
import { WorkspaceResourceDrawer } from './WorkspaceResourceDrawer';

export function WorkspaceSkillDetail({ location, skill, onClose, action, actionError, busy }: {
  location: WorkspaceSkillLocation;
  skill: WorkspaceSkill;
  onClose: () => void;
  action?: ReactNode;
  actionError?: string;
  busy?: boolean;
}) {
  const [detail, setDetail] = useState<SkillDetail | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [original, setOriginal] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [error, setError] = useState('');
  const { scope, id } = location;

  useEffect(() => {
    const request = new AbortController();
    setError('');
    void readSkill({ scope, id }, request.signal).then(result => {
      if (!request.signal.aborted) setDetail(result);
    }).catch(err => {
      if (!request.signal.aborted) setError(errorMessage(err));
    });
    return () => request.abort();
  }, [scope, id, attempt]);

  const download = async () => {
    setDownloading(true);
    setError('');
    try {
      await downloadSkillPackage(location, skill.id);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setDownloading(false);
    }
  };

  return (
    <WorkspaceResourceDrawer title={skill.title} subtitle={`${skill.category} · ${skill.id}`} onClose={onClose} busy={busy}
      footer={(skill.has_original || action) && <>
        {skill.has_original && <Button type="button" size="sm" variant="secondary" disabled={busy} loading={downloading} onClick={() => void download()}>
          <Download size={15} aria-hidden="true" /> {skill.source === 'octop' ? '下载 Octop 原包' : '下载技能包'}
        </Button>}
        {action}
      </>}>
      <div className="space-y-4">
        {(actionError || error) && <div role="alert" className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
          <p>{actionError || error}</p>
          {!detail && error && <Button type="button" size="sm" variant="secondary" className="mt-2" onClick={() => setAttempt(value => value + 1)}>重试</Button>}
        </div>}
        {detail ? (
          <>
            {detail.reference_reason && <p className="rounded-xl border border-steel-200 bg-steel-50 px-3 py-2 text-xs leading-5 text-steel-700">
              <span className="font-semibold">仅参考</span><span className="ml-2">{detail.reference_reason}</span>
            </p>}
            {detail.original_instructions && (
              <div role="group" aria-label="技能说明来源" className="flex flex-wrap gap-2">
                <Button type="button" size="sm" variant={!original ? 'subtle' : 'secondary'} aria-pressed={!original} onClick={() => setOriginal(false)}>沙箱用法</Button>
                <Button type="button" size="sm" variant={original ? 'subtle' : 'secondary'} aria-pressed={original} onClick={() => setOriginal(true)}>
                  {skill.source === 'octop' ? 'Octop 原版' : '包内原文'}
                </Button>
              </div>
            )}
            <div className="break-words rounded-xl border border-steel-100 p-3 text-sm sm:p-4">
              <Markdown content={(original && detail.original_instructions) || detail.instructions} allowImages={false} />
            </div>
            {detail.files.length > 0 && (
              <details className="rounded-xl border border-steel-200 bg-steel-50/70 px-3 py-2">
                <summary className="cursor-pointer text-xs font-semibold">原包文件 · {detail.files.length}</summary>
                <ul className="mt-2 space-y-1.5 border-t border-steel-200 pt-2 text-xs text-steel-600">
                  {detail.files.map(file => <li key={file} className="flex items-start gap-2">
                    <FileText size={13} aria-hidden="true" className="mt-0.5 shrink-0" />
                    <span className="min-w-0 break-all">{file}</span>
                  </li>)}
                </ul>
              </details>
            )}
          </>
        ) : !error && <div className="grid h-28 place-items-center"><Spinner className="h-5 w-5" label="加载技能详情" /></div>}
      </div>
    </WorkspaceResourceDrawer>
  );
}
