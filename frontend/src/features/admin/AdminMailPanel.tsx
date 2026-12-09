import { useEffect, useRef, useState, type FormEvent } from 'react';
import { createPortal } from 'react-dom';
import { ClipboardPenLine, MailCheck, RefreshCw, Send } from 'lucide-react';
import { Button } from '@/components/ui/Button';
import { Spinner } from '@/components/ui/Spinner';
import { RecipientPicker } from './RecipientPicker';
import {
  ADMIN_PAGE_SIZE, MAIL_BODY_LIMIT, AdminRequestError, adminError, previewMail, readCampaigns, sendMail,
  type Audience, type CampaignPage, type MailCategory, type MailDraft, type MailPreview, type Recipient,
} from './api';
import type { OverviewMailDrafts } from './mailContent';

const categoryNames: Record<MailCategory, string> = {
  maintenance: '停服维护', release: '服务上新', digest: '专家与技能动态', other: '其他通知',
};
const templates: Record<Exclude<MailCategory, 'other'>, Pick<MailDraft, 'subject' | 'body'>> = {
  maintenance: { subject: '平台计划维护通知', body: '您好，平台将于以下时间进行计划维护。\n\n维护时间（北京时间）\n\n受影响的服务\n\n预计恢复时间\n\n感谢您的理解。' },
  release: { subject: '平台服务上新', body: '您好，平台现已上线以下服务。\n\n新服务与适用场景\n\n使用入口\n\n欢迎体验。' },
  digest: { subject: '专家与技能市场动态', body: '您好，以下是近期值得关注的市场动态。\n\n新上架专家与技能\n\n热门专家与技能\n\n可在「我的空间」进入专家市场或技能市场查看。' },
};
const fieldClass = 'mt-1.5 w-full rounded-lg border border-steel-200 bg-white px-3 py-2 text-sm text-steel-900 outline-none focus:border-brand-400 focus:ring-2 focus:ring-brand-100';
const dateTime = new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', dateStyle: 'medium', timeStyle: 'short' });

interface Review { message: Audience & MailDraft & MailPreview; names: string[] }

export function AdminMailPanel({ active, draft, overview, importError, onDraft, onImport }: {
  active: boolean;
  draft: MailDraft;
  overview: { days: number; drafts: OverviewMailDrafts; loading: boolean; unavailable: boolean };
  importError: string;
  onDraft: (value: MailDraft) => void;
  onImport: (value: MailDraft) => void;
}) {
  const [scope, setScope] = useState<Audience['scope']>('selected');
  const [selected, setSelected] = useState<Recipient[]>([]);
  const [review, setReview] = useState<Review>();
  const [reviewing, setReviewing] = useState(false);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState('');
  const [sendError, setSendError] = useState('');
  const [message, setMessage] = useState('');
  const [offset, setOffset] = useState(0);
  const [revision, setRevision] = useState(0);
  const [history, setHistory] = useState<CampaignPage>();
  const [historyError, setHistoryError] = useState('');
  const sendingRef = useRef(false);
  const importCategory = draft.category === 'digest' || draft.category === 'release' ? draft.category : undefined;
  const overviewDraft = importCategory ? overview.drafts[importCategory] : undefined;
  const overviewHint = overviewDraft ? `引用运营概览近 ${overview.days} 天的数据。`
    : overview.loading ? '正在加载运营概览…'
    : overview.unavailable ? '市场数据暂不可用，可在运营概览刷新。' : `近 ${overview.days} 天暂无可导入的条目。`;

  useEffect(() => {
    if (!active) return;
    const abort = new AbortController();
    let timer: number | undefined;
    const refresh = async () => {
      try {
        const page = await readCampaigns(offset, abort.signal);
        if (abort.signal.aborted) return;
        setHistory(page);
        setHistoryError('');
        if (page.items.some(item => item.pending > 0)) timer = window.setTimeout(() => void refresh(), 2500);
      } catch (err) {
        if (!abort.signal.aborted) setHistoryError(adminError(err));
      }
    };
    void refresh();
    return () => { abort.abort(); window.clearTimeout(timer); };
  }, [active, offset, revision]);

  function selectUser(user: Recipient) {
    setSelected(previous => previous.some(item => item.user_id === user.user_id)
      ? previous.filter(item => item.user_id !== user.user_id)
      : [...previous, user]);
  }

  async function prepare(event: FormEvent) {
    event.preventDefault();
    if (reviewing || sending) return;
    setError('');
    setMessage('');
    const recipients = scope === 'selected' ? selected : [];
    const fields = { ...draft, subject: draft.subject.trim(), body: draft.body.trim() };
    if (!fields.subject || !fields.body) { setError('请填写邮件主题和正文。'); return; }
    if (scope === 'selected' && !recipients.length) { setError('请先选择收件人。'); return; }
    const audience = { scope, user_ids: recipients.map(user => user.user_id) };
    setReviewing(true);
    try {
      const preview = await previewMail(audience);
      if (!preview.recipients) { setError('当前范围没有已绑定邮箱的收件人。'); return; }
      setSendError('');
      setReview({ message: { ...fields, ...audience, ...preview }, names: recipients.map(user => user.username) });
    } catch (err) { setError(adminError(err)); }
    finally { setReviewing(false); }
  }

  async function confirm() {
    if (!review || sendingRef.current) return;
    sendingRef.current = true;
    setSending(true);
    setSendError('');
    try {
      await sendMail(review.message);
      setReview(undefined);
      onDraft({ ...draft, subject: '', body: '' });
      setMessage('邮件已加入发送队列。');
      setOffset(0);
      setRevision(value => value + 1);
    } catch (err) {
      if (err instanceof AdminRequestError && err.status === 409) {
        setReview(undefined);
        setError(err.message);
      } else setSendError(adminError(err));
    } finally {
      sendingRef.current = false;
      setSending(false);
    }
  }

  function fillTemplate() {
    if (draft.category === 'other') return;
    const template = templates[draft.category];
    onDraft({ ...draft, subject: draft.subject || template.subject, body: draft.body || template.body });
  }

  function showHistoryPage(nextOffset: number) {
    setHistory(undefined);
    setOffset(nextOffset);
  }

  return <div className={active ? 'grid min-w-0 items-start gap-4 xl:grid-cols-[minmax(0,1.2fr)_minmax(0,0.8fr)]' : 'hidden'}>
    <form className="surface min-w-0 space-y-4 p-4 sm:p-5" onSubmit={event => void prepare(event)}>
      <div className="flex items-center gap-2 text-steel-900">
        <ClipboardPenLine size={19} className="text-brand-700" aria-hidden="true" /><h2 className="text-base font-semibold">撰写通知</h2>
      </div>
      {history?.smtp_issue && <p role="status" className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">{history.smtp_issue}</p>}
      <fieldset className="space-y-2">
        <legend className="text-sm font-medium text-steel-800">收件范围</legend>
        <div className="flex flex-wrap gap-2">
          {([['selected', '指定用户'], ['all', '所有用户']] as const).map(([option, label]) => (
            <label key={option} className="flex cursor-pointer items-center gap-2 rounded-lg border border-steel-200 px-3 py-2 text-sm text-steel-800 has-[:checked]:border-brand-300 has-[:checked]:bg-brand-50">
              <input type="radio" name="admin-mail-scope" checked={option === scope} onChange={() => setScope(option)} className="accent-brand-600" />{label}
            </label>
          ))}
        </div>
        {scope === 'selected' ? <RecipientPicker active={active} selected={selected} onSelect={selectUser} /> :
          <p className="text-xs text-steel-500">已绑定邮箱的账号将逐封收件，未绑定账号会计入跳过人数。</p>}
      </fieldset>
      <div className="flex flex-wrap items-end gap-2">
        <label className="min-w-40 flex-1 text-sm font-medium text-steel-800">
          通知类型
          <select className={fieldClass} value={draft.category} onChange={event => onDraft({ ...draft, category: event.target.value as MailCategory })}>
            {Object.entries(categoryNames).map(([value, label]) => <option value={value} key={value}>{label}</option>)}
          </select>
        </label>
        <Button type="button" variant="secondary" disabled={draft.category === 'other' || Boolean(draft.subject && draft.body)} onClick={fillTemplate}>填入模板</Button>
        {importCategory && <Button type="button" variant="subtle" disabled={!overviewDraft} aria-describedby="admin-mail-overview-hint"
          onClick={() => { if (overviewDraft) onImport(overviewDraft); }}>从运营概览导入</Button>}
      </div>
      {importCategory && <p id="admin-mail-overview-hint" className="text-xs text-steel-500">{overviewHint}</p>}
      {importError && <p role="alert" className="text-sm text-rose-700">{importError}</p>}
      <label className="block text-sm font-medium text-steel-800">
        邮件主题
        <input className={fieldClass} required maxLength={160} value={draft.subject} onChange={event => onDraft({ ...draft, subject: event.target.value })} />
      </label>
      <label className="block text-sm font-medium text-steel-800">
        邮件正文
        <textarea className={`${fieldClass} min-h-40 resize-y font-normal leading-6`} required rows={6} maxLength={MAIL_BODY_LIMIT} value={draft.body}
          onChange={event => onDraft({ ...draft, body: event.target.value })} />
      </label>
      {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
      {message && !draft.subject && !draft.body && <p role="status" className="flex items-center gap-2 text-sm text-emerald-700"><MailCheck size={17} aria-hidden="true" />{message}</p>}
      <div className="flex justify-end border-t border-steel-100 pt-4">
        <Button type="submit" loading={reviewing} disabled={sending || Boolean(history?.smtp_issue)}><Send size={16} aria-hidden="true" />预览并发送</Button>
      </div>
    </form>

    <section className="surface min-w-0 p-4 sm:p-5" aria-labelledby="admin-history-title">
      <div className="flex items-center justify-between gap-2">
        <h2 id="admin-history-title" className="text-base font-semibold text-steel-900">发送记录</h2>
        <Button type="button" variant="secondary" size="sm" onClick={() => setRevision(value => value + 1)}><RefreshCw size={14} aria-hidden="true" />刷新</Button>
      </div>
      {historyError && <p className="mt-3 text-sm text-rose-700" role="alert">{historyError}</p>}
      {!history && !historyError && <div className="py-6 text-center"><Spinner label="加载发送记录…" /></div>}
      {history?.items.length === 0 && <p className="mt-5 text-sm text-steel-500">暂无发送记录。</p>}
      {history && <ul className="mt-2 divide-y divide-steel-100">
        {history.items.map(item => <li key={item.id} className="space-y-2 py-3.5">
          <h3 className="break-words text-sm font-medium text-steel-900">{item.subject}</h3>
          <p className="text-xs text-steel-500">{categoryNames[item.category]} · {item.scope === 'all' ? '所有用户' : '指定用户'} · {dateTime.format(item.created_at * 1000)}</p>
          <div className="flex flex-wrap gap-x-3 gap-y-1 text-xs tabular-nums text-steel-600">
            {item.pending > 0 && <span className="text-brand-700">待处理 {item.pending}</span>}
            <span className="text-emerald-700">SMTP 已接收 {item.accepted}</span>
            {item.failed > 0 && <span className="text-rose-700">失败 {item.failed}</span>}
            {item.uncertain > 0 && <span className="text-amber-800">待核实 {item.uncertain}</span>}
            {item.skipped > 0 && <span>跳过 {item.skipped}</span>}
          </div>
          {item.delivery_message && <p className="break-words text-xs text-steel-600">{item.delivery_message}</p>}
        </li>)}
      </ul>}
      {(offset > 0 || history?.has_more) && <div className="flex justify-end gap-1 border-t border-steel-100 pt-2">
        <Button type="button" size="sm" variant="ghost" disabled={!offset} onClick={() => showHistoryPage(offset - ADMIN_PAGE_SIZE)}>上一页</Button>
        <Button type="button" size="sm" variant="ghost" disabled={!history?.has_more} onClick={() => showHistoryPage(offset + ADMIN_PAGE_SIZE)}>下一页</Button>
      </div>}
    </section>
    {active && review && <ReviewDialog review={review} sending={sending} error={sendError} onBack={() => setReview(undefined)} onSend={() => void confirm()} />}
  </div>;
}

function ReviewDialog({ review, sending, error, onBack, onSend }: {
  review: Review; sending: boolean; error: string; onBack: () => void; onSend: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    dialog?.showModal();
    return () => dialog?.close();
  }, []);
  const { message, names } = review;

  return createPortal(<dialog ref={ref} aria-labelledby="admin-review-title" onCancel={event => { event.preventDefault(); if (!sending) onBack(); }}
    className="m-auto max-h-[calc(100svh-24px)] w-[min(560px,calc(100vw-24px))] overflow-y-auto rounded-2xl border border-steel-200 bg-white p-5 shadow-soft backdrop:bg-steel-900/40 sm:p-6">
    <h2 id="admin-review-title" className="text-lg font-semibold text-steel-900">确认邮件通知</h2>
    <p className="mt-2 text-sm text-steel-700">{message.scope === 'all' ? '所有用户' : '指定用户'} · 发送 {message.recipients} 人{message.skipped ? ` · 跳过 ${message.skipped} 人` : ''}</p>
    {!!names.length && <p className="mt-1 max-h-20 overflow-y-auto break-words text-xs text-steel-500">{names.join('、')}</p>}
    <div className="mt-4 space-y-2 rounded-xl bg-steel-50 p-4">
      <p className="break-words text-sm font-semibold text-steel-900">{message.subject}</p>
      <p className="max-h-[35vh] overflow-y-auto whitespace-pre-wrap break-words text-sm leading-6 text-steel-700">{message.body}</p>
    </div>
    {error && <p role="alert" className="mt-3 text-sm text-rose-700">{error}</p>}
    <div className="mt-5 flex flex-wrap justify-end gap-2">
      <Button type="button" variant="secondary" autoFocus disabled={sending} onClick={onBack}>返回编辑</Button>
      <Button type="button" loading={sending} onClick={onSend}><Send size={16} aria-hidden="true" />确认发送</Button>
    </div>
  </dialog>, document.body);
}
