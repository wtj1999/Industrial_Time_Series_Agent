import { useEffect, useRef, useState, type FormEvent } from 'react';
import { createPortal } from 'react-dom';
import { Megaphone, Pencil, Plus, RefreshCw, X } from 'lucide-react';
import { useRefreshAnnouncements } from '@/components/announcements/AnnouncementCenter';
import { ANNOUNCEMENT_CATEGORIES, ANNOUNCEMENT_TARGET_LABELS } from '@/components/announcements/feed';
import { Button } from '@/components/ui/Button';
import { Spinner } from '@/components/ui/Spinner';
import { adminError, readAdminAnnouncements, savePlatformAnnouncement, type AdminAnnouncement, type AnnouncementDraft } from './api';

const dateTime = new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', dateStyle: 'medium', timeStyle: 'short' });
const field = 'mt-1.5 w-full rounded-lg border border-steel-200 bg-white px-3 py-2 text-sm text-steel-900 outline-none focus:border-brand-400 focus:ring-2 focus:ring-brand-100';

const status = (item: AdminAnnouncement) => !item.published ? '草稿' : Date.parse(item.publishedAt) > Date.now() ? '待发布' : '已发布';
const statusClass = { 草稿: 'bg-steel-100 text-steel-700', 待发布: 'bg-brand-50 text-brand-700', 已发布: 'bg-emerald-50 text-emerald-800' };

export function AdminAnnouncementsPanel({ active }: { active: boolean }) {
  const [items, setItems] = useState<AdminAnnouncement[]>([]);
  const [editing, setEditing] = useState<AdminAnnouncement | null>();
  const [revision, setRevision] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const refreshFeed = useRefreshAnnouncements();

  useEffect(() => {
    if (!active) return;
    const abort = new AbortController();
    setLoading(true);
    setError('');
    void readAdminAnnouncements(abort.signal).then(result => {
      if (!abort.signal.aborted) setItems(result.items);
    }).catch(err => {
      if (!abort.signal.aborted) setError(adminError(err));
    }).finally(() => {
      if (!abort.signal.aborted) setLoading(false);
    });
    return () => abort.abort();
  }, [active, revision]);

  function openEditor(item: AdminAnnouncement | null) {
    setMessage('');
    setEditing(item);
  }

  function saved(item: AdminAnnouncement) {
    setItems(previous => {
      const updated = previous.some(entry => entry.id === item.id)
        ? previous.map(entry => entry.id === item.id ? item : entry) : [...previous, item];
      return updated.sort((a, b) => Date.parse(b.publishedAt) - Date.parse(a.publishedAt));
    });
    setMessage(editing?.published && !item.published ? '公告已撤下。' : '公告已保存。');
    setEditing(undefined);
    refreshFeed?.();
  }

  if (!active) return null;

  return <section className="surface p-4 sm:p-5" aria-labelledby="admin-announcements-title">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div>
        <h2 id="admin-announcements-title" className="flex items-center gap-2 text-base font-semibold text-steel-900">
          <Megaphone size={18} className="text-brand-700" aria-hidden="true" />平台公告
        </h2>
        <p className="mt-1 text-xs text-steel-500">用户侧展示最近 7 天的已发布公告，时间按北京时间。</p>
      </div>
      <div className="flex flex-wrap gap-2">
        <Button type="button" size="sm" variant="secondary" disabled={loading} onClick={() => setRevision(value => value + 1)}>
          <RefreshCw size={14} aria-hidden="true" />刷新
        </Button>
        <Button type="button" size="sm" disabled={loading} onClick={() => openEditor(null)}><Plus size={16} aria-hidden="true" />新建公告</Button>
      </div>
    </div>
    {message && <p role="status" className="mt-4 text-sm text-emerald-700">{message}</p>}
    {error && <p role="alert" className="mt-4 text-sm text-rose-700">{error}</p>}
    {loading && <div className="py-6 text-center"><Spinner label="加载平台公告…" /></div>}
    {!loading && !error && items.length === 0 && <p className="py-6 text-sm text-steel-500">暂无平台公告。</p>}
    {items.length > 0 && <ul className="mt-3 divide-y divide-steel-100">
      {items.map(item => {
        const state = status(item);
        return <li key={item.id} className="flex items-start gap-3 py-3.5">
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="break-words text-sm font-semibold text-steel-900">{item.title}</h3>
              <span className={`rounded-md px-2 py-0.5 text-xs ${statusClass[state]}`}>{state}</span>
            </div>
            <p className="mt-1 break-words text-xs text-steel-500">{ANNOUNCEMENT_CATEGORIES[item.category]} · <time dateTime={item.publishedAt}>{dateTime.format(new Date(item.publishedAt))}</time></p>
            <p className="mt-1.5 line-clamp-2 break-words text-sm text-steel-700">{item.summary}</p>
          </div>
          <Button type="button" size="sm" variant="ghost" disabled={loading} aria-label={`编辑${item.title}`} onClick={() => openEditor(item)}>
            <Pencil size={15} aria-hidden="true" />编辑
          </Button>
        </li>;
      })}
    </ul>}
    {editing !== undefined && <AnnouncementEditor item={editing} onClose={() => setEditing(undefined)} onSaved={saved} />}
  </section>;
}

function beijingInput(value: string | number): string {
  return new Date(new Date(value).getTime() + 8 * 60 * 60 * 1000).toISOString().slice(0, 19);
}

function newAnnouncementId(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return 'announcement-' + Array.from(bytes, value => value.toString(16).padStart(2, '0')).join('');
}

function AnnouncementEditor({ item, onClose, onSaved }: {
  item: AdminAnnouncement | null;
  onClose: () => void;
  onSaved: (item: AdminAnnouncement) => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const [itemId] = useState(() => item?.id ?? newAnnouncementId());
  const [draft, setDraft] = useState<AnnouncementDraft>(() => item ? {
    title: item.title, category: item.category, summary: item.summary, details: item.details,
    publishedAt: beijingInput(item.publishedAt), target: item.target, published: item.published,
  } : {
    title: '', category: 'notice', summary: '', details: [], publishedAt: beijingInput(Date.now()), published: false,
  });
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    const dialog = ref.current;
    dialog?.showModal();
    return () => dialog?.close();
  }, []);

  const timeWithSeconds = draft.publishedAt.length === 16 ? `${draft.publishedAt}:00` : draft.publishedAt;
  const publishedAt = item && timeWithSeconds === beijingInput(item.publishedAt) ? item.publishedAt : `${timeWithSeconds}+08:00`;
  const submitLabel = draft.published
    ? Date.parse(publishedAt) > Date.now() ? '保存排期' : item?.published ? '保存修改' : '保存并发布'
    : item?.published ? '撤下并保存' : '保存草稿';

  async function save(event: FormEvent) {
    event.preventDefault();
    if (saving) return;
    if (!draft.title.trim() || !draft.summary.trim()) { setError('请填写公告标题和摘要。'); return; }
    if (!Number.isFinite(Date.parse(publishedAt))) { setError('请填写有效的发布时间。'); return; }
    setError('');
    setSaving(true);
    try {
      const result = await savePlatformAnnouncement(itemId, {
        ...draft, publishedAt, details: draft.details.filter(line => line.trim()), revision: item?.revision ?? 0,
      });
      onSaved(result);
    } catch (err) { setError(adminError(err)); }
    finally { setSaving(false); }
  }

  return createPortal(<dialog ref={ref} aria-labelledby="announcement-editor-title"
    onCancel={event => { event.preventDefault(); if (!saving) onClose(); }}
    className="m-auto max-h-[calc(100svh-24px)] w-[min(680px,calc(100vw-24px))] overflow-y-auto rounded-2xl border border-steel-200 bg-white p-4 shadow-soft backdrop:bg-steel-900/40 sm:p-6">
    <header className="flex items-center justify-between gap-2">
      <h2 id="announcement-editor-title" className="text-lg font-semibold text-steel-900">{item ? '编辑平台公告' : '新建平台公告'}</h2>
      <Button type="button" size="icon" variant="ghost" disabled={saving} onClick={onClose} aria-label="关闭公告编辑"><X size={18} aria-hidden="true" /></Button>
    </header>
    <form className="mt-4 space-y-4" onSubmit={event => void save(event)}>
      <fieldset disabled={saving} className="min-w-0 space-y-4">
        <label className="block text-sm font-medium text-steel-800">公告标题
          <input autoFocus required maxLength={120} className={field} value={draft.title} onChange={event => setDraft({ ...draft, title: event.target.value })} />
        </label>
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="block text-sm font-medium text-steel-800">公告分类
            <select className={field} value={draft.category} onChange={event => setDraft({ ...draft, category: event.target.value as AnnouncementDraft['category'] })}>
              {Object.entries(ANNOUNCEMENT_CATEGORIES).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
            </select>
          </label>
          <label className="block text-sm font-medium text-steel-800">跳转入口
            <select className={field} value={draft.target ?? ''} onChange={event => setDraft({ ...draft, target: (event.target.value || undefined) as AnnouncementDraft['target'] })}>
              <option value="">无跳转</option>
              {Object.entries(ANNOUNCEMENT_TARGET_LABELS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
            </select>
          </label>
          <label className="block text-sm font-medium text-steel-800">发布时间（北京时间）
            <input type="datetime-local" step={1} required className={field} value={draft.publishedAt} onChange={event => setDraft({ ...draft, publishedAt: event.target.value })} />
          </label>
          <label className="block text-sm font-medium text-steel-800">发布状态
            <select className={field} value={draft.published ? 'published' : 'draft'} onChange={event => setDraft({ ...draft, published: event.target.value === 'published' })}>
              <option value="draft">草稿</option>
              <option value="published">发布</option>
            </select>
          </label>
        </div>
        <label className="block text-sm font-medium text-steel-800">公告摘要
          <textarea required rows={3} maxLength={600} className={`${field} resize-y font-normal`} value={draft.summary} onChange={event => setDraft({ ...draft, summary: event.target.value })} />
        </label>
        <div className="space-y-2">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-sm font-medium text-steel-800">详情条目</h3>
            <Button type="button" size="sm" variant="secondary" disabled={draft.details.length >= 12} onClick={() => setDraft({ ...draft, details: [...draft.details, ''] })}>
              <Plus size={15} aria-hidden="true" />添加详情
            </Button>
          </div>
          {draft.details.map((line, index) => <div key={index} className="flex items-start gap-2">
            <textarea rows={2} maxLength={1000} aria-label={`详情 ${index + 1}`} className={`${field} mt-0 min-w-0 flex-1 resize-y`} value={line} onChange={event => {
              setDraft({ ...draft, details: draft.details.map((value, i) => i === index ? event.target.value : value) });
            }} />
            <Button type="button" size="icon" variant="ghost" aria-label={`移除详情 ${index + 1}`} onClick={() => setDraft({ ...draft, details: draft.details.filter((_, i) => i !== index) })}>
              <X size={16} aria-hidden="true" />
            </Button>
          </div>)}
        </div>
      </fieldset>
      {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
      <div className="flex justify-end gap-2 border-t border-steel-100 pt-4">
        <Button type="button" variant="secondary" disabled={saving} onClick={onClose}>取消</Button>
        <Button type="submit" loading={saving}>{submitLabel}</Button>
      </div>
    </form>
  </dialog>, document.body);
}
