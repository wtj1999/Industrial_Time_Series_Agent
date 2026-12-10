import { useId, useState } from 'react';
import { Button } from '@/components/ui/Button';
import { errorMessage } from '../api';
import { WorkspaceResourceDrawer } from '../WorkspaceResourceDrawer';
import { publishKnowledge, saveKnowledge, type KnowledgeBase, type KnowledgeDefinition } from './api';

const inputClass = 'w-full rounded-lg border border-steel-200 bg-white px-3 py-2 text-sm font-normal focus:border-brand-500 focus:outline-none';

export function KnowledgeSettingsDrawer({ base, onClose, onSaved }: {
  base?: KnowledgeBase; onClose: () => void; onSaved: (base: KnowledgeBase) => void;
}) {
  const formId = useId();
  const [values, setValues] = useState<KnowledgeDefinition>({
    title: base?.title ?? '', description: base?.description ?? '',
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const save = async () => {
    if (busy || !values.title.trim()) return;
    setBusy(true);
    setError('');
    try {
      onSaved(await saveKnowledge(values, base?.id));
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return <WorkspaceResourceDrawer title={base ? '知识库设置' : '新建知识库'} subtitle={base?.title} busy={busy} onClose={onClose} footer={<>
    <Button type="button" size="sm" variant="secondary" disabled={busy} onClick={onClose}>取消</Button>
    <Button type="submit" size="sm" form={formId} loading={busy} disabled={!values.title.trim()}>{base ? '保存设置' : '创建知识库'}</Button>
  </>}>
    <form id={formId} onSubmit={event => { event.preventDefault(); void save(); }}>
      <fieldset disabled={busy} className="space-y-4">
        <label className="block space-y-1.5 text-xs font-medium text-steel-800">
          <span>知识库名称</span>
          <input required maxLength={80} value={values.title} className={inputClass}
            onChange={event => setValues({ ...values, title: event.target.value })} />
        </label>
        <label className="block space-y-1.5 text-xs font-medium text-steel-800">
          <span>知识库说明</span>
          <textarea rows={3} maxLength={512} value={values.description} className={inputClass}
            onChange={event => setValues({ ...values, description: event.target.value })} />
        </label>
      </fieldset>
    </form>
    {error && <p role="alert" className="mt-3 rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700">{error}</p>}
  </WorkspaceResourceDrawer>;
}

export function KnowledgePublicationDrawer({ base, onClose, onSaved }: {
  base: KnowledgeBase; onClose: () => void; onSaved: (published: boolean) => void;
}) {
  const [busy, setBusy] = useState<'publish' | 'unpublish' | null>(null);
  const [error, setError] = useState('');
  const save = async (published: boolean) => {
    if (busy) return;
    setBusy(published ? 'publish' : 'unpublish');
    setError('');
    try {
      await publishKnowledge(base.id, published);
      onSaved(published);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(null);
    }
  };

  return <WorkspaceResourceDrawer title={base.publication_id ? '管理发布' : '发布到知识市场'} subtitle={base.title}
    busy={!!busy} onClose={onClose} footer={<>
      {base.publication_id && <Button type="button" size="sm" variant="ghost" className="mr-auto text-rose-700"
        disabled={!!busy} loading={busy === 'unpublish'} onClick={() => void save(false)}>下架知识库</Button>}
      <Button type="button" size="sm" variant="secondary" disabled={!!busy} onClick={onClose}>取消</Button>
      <Button type="button" size="sm" loading={busy === 'publish'} disabled={!!busy} onClick={() => void save(true)}>
        {base.publication_id ? '更新发布' : '发布知识库'}
      </Button>
    </>}>
    <p className="text-sm leading-6 text-steel-700">发布时将当前知识库保存为市场版本，供平台用户安装。再次发布会更新市场版本，用户此前安装的版本会继续可用。</p>
    {error && <p role="alert" className="mt-3 rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700">{error}</p>}
  </WorkspaceResourceDrawer>;
}
