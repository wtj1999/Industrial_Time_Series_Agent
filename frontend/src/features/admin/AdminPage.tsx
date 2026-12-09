import { useEffect, useRef, useState } from 'react';
import { ChartNoAxesCombined, Mail, Megaphone, ShieldCheck } from 'lucide-react';
import { useSearchParams } from 'react-router-dom';
import { Button } from '@/components/ui/Button';
import { AdminOverview, type OverviewSnapshot } from './AdminOverview';
import { AdminMailPanel } from './AdminMailPanel';
import { AdminAnnouncementsPanel } from './AdminAnnouncementsPanel';
import { MAIL_BODY_LIMIT, readAccountOverview, readWorkspaceOverview, type MailDraft } from './api';
import { buildOverviewMarket } from './mailContent';

const tabs = [
  { id: 'overview', label: '运营概览', icon: ChartNoAxesCombined },
  { id: 'mail', label: '邮件通知', icon: Mail },
  { id: 'announcements', label: '平台公告', icon: Megaphone },
] as const;

export default function AdminPage() {
  const [params, setParams] = useSearchParams();
  const tab = tabs.find(item => item.id === params.get('tab'))?.id ?? 'overview';
  const needsOverview = tab !== 'announcements';
  const [draft, setDraft] = useState<MailDraft>({ category: 'other', subject: '', body: '' });
  const [importError, setImportError] = useState('');
  const [days, setDays] = useState(7);
  const [revision, setRevision] = useState(0);
  const [snapshot, setSnapshot] = useState<{ days: number; revision: number; data: OverviewSnapshot }>();
  const scroll = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!needsOverview) return;
    const abort = new AbortController();
    void Promise.allSettled([readAccountOverview(days, abort.signal), readWorkspaceOverview(days, abort.signal)]).then(([accounts, workspace]) => {
      if (!abort.signal.aborted) setSnapshot({ days, revision, data: { accounts, workspace } });
    });
    return () => abort.abort();
  }, [days, revision, needsOverview]);

  useEffect(() => { scroll.current?.scrollTo(0, 0); }, [tab]);

  const result = snapshot?.days === days && snapshot.revision === revision ? snapshot.data : undefined;
  const workspace = result?.workspace.status === 'fulfilled' ? result.workspace.value : null;
  const market = workspace ? buildOverviewMarket(workspace, days) : undefined;

  function updateDraft(next: MailDraft) {
    setImportError('');
    setDraft(next);
  }

  function importDraft(source: MailDraft) {
    const body = draft.body.includes(source.body) ? draft.body : [draft.body.trimEnd(), source.body].filter(Boolean).join('\n\n');
    if (body.length > MAIL_BODY_LIMIT) {
      setImportError('导入后正文将超过 16,000 字，请缩短正文或逐条导入。');
      return;
    }
    updateDraft({ category: source.category, subject: draft.subject.trim() ? draft.subject : source.subject, body });
  }

  function quoteToMail(source: MailDraft) {
    importDraft(source);
    setParams({ tab: 'mail' });
  }

  return (
    <div ref={scroll} className="min-h-0 flex-1 overflow-y-auto bg-steel-50">
      <div className="mx-auto max-w-[1400px] space-y-5 p-3 sm:p-5 xl:px-7">
        <header className="surface flex flex-wrap items-center justify-between gap-4 px-4 py-3.5 sm:px-5">
          <div className="flex items-center gap-3">
            <span className="grid h-10 w-10 place-items-center rounded-xl bg-brand-50 text-brand-700"><ShieldCheck size={21} aria-hidden="true" /></span>
            <h1 className="text-lg font-semibold text-steel-900">管理员空间</h1>
          </div>
          <nav aria-label="管理员空间功能" className="flex flex-wrap gap-1 rounded-xl bg-steel-100 p-1">
            {tabs.map(({ id, label, icon: Icon }) => <Button key={id} type="button" size="sm" variant={tab === id ? 'secondary' : 'ghost'}
              aria-pressed={tab === id} onClick={() => setParams(id === 'overview' ? {} : { tab: id })}>
              <Icon size={15} aria-hidden="true" /> {label}
            </Button>)}
          </nav>
        </header>
        {tab === 'overview' && <AdminOverview days={days} result={result} market={market} onDays={setDays}
          onRefresh={() => setRevision(value => value + 1)} onQuote={quoteToMail} />}
        <AdminMailPanel active={tab === 'mail'} draft={draft} onDraft={updateDraft} onImport={importDraft} importError={importError}
          overview={{ days, drafts: market?.drafts ?? {}, loading: !result, unavailable: result?.workspace.status === 'rejected' }} />
        <AdminAnnouncementsPanel active={tab === 'announcements'} />
      </div>
    </div>
  );
}
