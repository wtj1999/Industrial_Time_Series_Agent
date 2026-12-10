import { useEffect, useRef, useState } from 'react';
import { Download, FileText, Pencil, Plus, RotateCcw, Trash2, Upload } from 'lucide-react';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { IconButton } from '@/components/ui/IconButton';
import { Spinner } from '@/components/ui/Spinner';
import { formatBytes } from '@/utils/format';
import { errorMessage } from '../api';
import { WorkspaceResourceDrawer } from '../WorkspaceResourceDrawer';
import {
  ACCEPTED_KNOWLEDGE_FILES, deleteKnowledge, deleteKnowledgeDocument, downloadKnowledgeDocument, installKnowledge, readKnowledge,
  retryKnowledgeDocument, uploadKnowledgeDocument, type KnowledgeBase, type KnowledgeDetails, type KnowledgeScope, type KnowledgeStatus,
} from './api';

const statusLabels: Record<KnowledgeStatus, string> = { queued: '等待索引', indexing: '正在索引', ready: '已索引', failed: '索引失败' };
const isPending = (status: KnowledgeStatus) => status === 'queued' || status === 'indexing';

export function KnowledgeDetailDrawer({ id, title, scope, onEdit, onPublish, onInstalled, onDeleted, onClose }: {
  id: string;
  title: string;
  scope: KnowledgeScope;
  onEdit: (base: KnowledgeBase) => void;
  onPublish: (base: KnowledgeBase) => void;
  onInstalled: (id: string, title: string) => void;
  onDeleted: () => void;
  onClose: () => void;
}) {
  const [detail, setDetail] = useState<KnowledgeDetails | null>(null);
  const [loadError, setLoadError] = useState('');
  const [actionError, setActionError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState('');
  const [removing, setRemoving] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const picker = useRef<HTMLInputElement>(null);

  const market = scope === 'market';
  const base = detail && 'installed_from' in detail ? detail : null;
  const publication = detail && 'installed_id' in detail ? detail : null;
  const builtin = detail && 'collection' in detail ? detail : null;
  const owned = scope === 'mine' && base !== null;
  const editable = owned && !base?.installed_from;
  const documents = detail?.documents ?? [];

  useEffect(() => {
    const controller = new AbortController();
    let timer: number | undefined;
    setLoadError('');
    const refresh = async () => {
      try {
        const result = await readKnowledge(id, market, controller.signal);
        if (controller.signal.aborted) return;
        setDetail(result);
        if (result.documents.some(doc => isPending(doc.status))) timer = window.setTimeout(() => void refresh(), 2000);
      } catch (err) {
        if (!controller.signal.aborted) setLoadError(errorMessage(err));
      }
    };
    void refresh();
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [id, market, attempt]);

  const perform = async (action: string, operation: () => Promise<unknown>, reload = false) => {
    if (busy) return;
    setBusy(action);
    setActionError('');
    setNotice('');
    try {
      await operation();
      setRemoving(null);
    } catch (err) {
      setActionError(errorMessage(err));
    } finally {
      if (reload) setAttempt(value => value + 1);
      setBusy('');
    }
  };

  const upload = (files: File[]) => perform('upload', async () => {
    let accepted = 0;
    const failures = [];
    for (const file of files) {
      try {
        await uploadKnowledgeDocument(id, file);
        accepted += 1;
      } catch (err) {
        failures.push(`「${file.name}」上传失败。${errorMessage(err)}`);
      }
    }
    if (accepted) setNotice(`已上传 ${accepted} 个文件。`);
    if (failures.length) throw new Error(failures.join('\n'));
  }, true);

  const install = () => {
    if (publication?.installed_id) onInstalled(publication.installed_id, publication.title);
    else void perform('install', async () => {
      const installed = await installKnowledge(id);
      onInstalled(installed.id, installed.title);
    });
  };

  return <WorkspaceResourceDrawer title={detail?.title ?? title}
    subtitle={publication ? `${publication.author} 发布` : base?.installed_from ? `市场安装 · ${base.author}` : builtin ? '内置知识' : undefined}
    busy={!!busy} onClose={onClose} footer={removing === id ? <>
      <Button type="button" size="sm" variant="secondary" disabled={!!busy} onClick={() => setRemoving(null)}>取消</Button>
      <Button type="button" size="sm" variant="danger" loading={busy === 'delete'}
        onClick={() => void perform('delete', async () => { await deleteKnowledge(id); onDeleted(); })}>
        {base?.installed_from ? '确认移除' : '确认删除'}
      </Button>
    </> : <>
      {owned && !loadError && <Button type="button" size="sm" variant="ghost" className="mr-auto text-rose-700"
        disabled={!!busy} onClick={() => setRemoving(id)}>{base?.installed_from ? '移除安装' : '删除知识库'}</Button>}
      <Button type="button" size="sm" variant="secondary" disabled={!!busy} onClick={onClose}>关闭</Button>
      {market && publication && !loadError && <Button type="button" size="sm" loading={busy === 'install'} onClick={install}>
        {publication.installed_id ? '打开我的知识' : '安装到我的知识'}
      </Button>}
    </>}>
    <div className="space-y-4">
      {loadError && <div role="alert" className="flex items-center gap-2 rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700">
        {loadError}<Button type="button" size="sm" variant="secondary" onClick={() => setAttempt(value => value + 1)}>重试</Button>
      </div>}
      {actionError && <p role="alert" className="whitespace-pre-line break-words rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700">{actionError}</p>}
      {notice && <p role="status" className="text-xs text-brand-700">{notice}</p>}
      {removing === id && <p className="rounded-xl border border-rose-200 bg-rose-50 p-3 text-sm leading-6 text-rose-800">
        {base?.installed_from ? '移除后，使用此安装版本的专家将无法继续检索。' : '删除后，此知识库的市场版本将下架。其他用户已安装的版本可继续使用。'}
      </p>}
      {!detail && !loadError && <div className="grid h-24 place-items-center"><Spinner className="h-5 w-5" label="加载知识库" /></div>}
      {detail && !loadError && removing !== id && <>
        {detail.description && <p className="whitespace-pre-wrap break-words text-sm leading-6 text-steel-700">{detail.description}</p>}
        {base && <div className="flex flex-wrap items-center gap-2">
          <Badge>{base.installed_from ? '已安装' : '私有'}</Badge>
          {base.publication_id && <Badge className="bg-brand-50 text-brand-700">已发布</Badge>}
          {editable && <div className="ml-auto flex flex-wrap gap-1">
            <Button type="button" size="sm" variant="ghost" disabled={!!busy} onClick={() => onEdit(base)}>
              <Pencil size={14} aria-hidden="true" /> 设置
            </Button>
            <Button type="button" size="sm" variant="ghost" disabled={!!busy} onClick={() => onPublish(base)}>
              <Upload size={14} aria-hidden="true" /> {base.publication_id ? '管理发布' : '发布'}
            </Button>
          </div>}
        </div>}
        {builtin ? <div className="space-y-2 rounded-xl border border-steel-200 bg-steel-50/60 p-3">
          <p className="text-xs text-steel-700">Milvus 集合 <code className="break-all">{builtin.collection}</code></p>
          <p className="text-xs text-steel-500">可在专家的知识库设置中添加。文件索引由平台维护。</p>
        </div> : <section aria-label="知识文件" className="space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h4 className="text-sm font-semibold text-steel-900">文件（{documents.length}）</h4>
            {editable && <>
              <input ref={picker} type="file" multiple accept={ACCEPTED_KNOWLEDGE_FILES} className="hidden"
                onChange={event => {
                  const files = Array.from(event.target.files ?? []);
                  event.target.value = '';
                  if (files.length) void upload(files);
                }} />
              <Button type="button" size="sm" variant="subtle" loading={busy === 'upload'} disabled={!!busy}
                onClick={() => picker.current?.click()}><Plus size={14} aria-hidden="true" /> 上传文件</Button>
            </>}
          </div>
          {editable && <p className="text-xs text-steel-500">支持常见文本、PDF、DOCX、XLSX 和 PPTX 文件，单个上限 20 MiB。</p>}
          {documents.length ? <ul className="divide-y divide-steel-100 rounded-xl border border-steel-200">
            {documents.map(doc => <li key={doc.id} className="space-y-2 p-3">
              <div className="flex flex-wrap items-center gap-2">
                <FileText size={16} className="shrink-0 text-brand-600" aria-hidden="true" />
                <div className="min-w-0 flex-1">
                  <p className="break-words text-sm font-medium text-steel-900">{doc.filename}</p>
                  <p className="text-[11px] text-steel-500">{formatBytes(doc.size)}{doc.chunk_count > 0 && ` · ${doc.chunk_count} 个片段`}</p>
                </div>
                <Badge className={doc.status === 'failed' ? 'bg-rose-50 text-rose-700' : doc.status === 'ready' ? 'bg-emerald-50 text-emerald-700' : 'bg-brand-50 text-brand-700'}>
                  {statusLabels[doc.status]}
                </Badge>
                {editable && doc.status === 'failed' && <IconButton type="button" title={`重试索引 ${doc.filename}`} disabled={!!busy}
                  onClick={() => void perform(doc.id, () => retryKnowledgeDocument(id, doc.id), true)}><RotateCcw size={14} aria-hidden="true" /></IconButton>}
                {!market && <IconButton type="button" title={`下载 ${doc.filename}`} disabled={!!busy}
                  onClick={() => void perform(doc.id, () => downloadKnowledgeDocument(id, doc))}><Download size={14} aria-hidden="true" /></IconButton>}
                {editable && <IconButton type="button" title={`删除 ${doc.filename}`} disabled={!!busy}
                  onClick={() => setRemoving(doc.id)}><Trash2 size={14} className="text-rose-700" aria-hidden="true" /></IconButton>}
              </div>
              {doc.error && <p className="break-words text-xs text-rose-700">{doc.error}</p>}
              {removing === doc.id && <div className="flex flex-wrap items-center justify-end gap-2 rounded-lg bg-rose-50 px-2 py-1.5 text-xs text-rose-700">
                <span className="mr-auto">从此知识库删除文件？</span>
                <Button type="button" size="sm" variant="secondary" disabled={!!busy} onClick={() => setRemoving(null)}>取消</Button>
                <Button type="button" size="sm" variant="danger" loading={busy === doc.id}
                  onClick={() => void perform(doc.id, () => deleteKnowledgeDocument(id, doc.id), true)}>确认删除文件</Button>
              </div>}
            </li>)}
          </ul> : <p className="rounded-lg border border-dashed border-steel-200 p-4 text-center text-xs text-steel-500">还没有知识文件。</p>}
        </section>}
      </>}
    </div>
  </WorkspaceResourceDrawer>;
}
