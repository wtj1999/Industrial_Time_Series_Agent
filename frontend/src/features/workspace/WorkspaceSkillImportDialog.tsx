import { useEffect, useId, useRef, useState, type DragEvent } from 'react';
import { FolderOpen, Upload, X } from 'lucide-react';
import { Button } from '@/components/ui/Button';
import { IconButton } from '@/components/ui/IconButton';
import { Spinner } from '@/components/ui/Spinner';
import { errorMessage, importSkill, importSkillPackage, MAX_SKILL_BYTES, type WorkspaceSkill } from './api';

const MAX_PACKAGE_BYTES = 8 * 1024 * 1024;
const MAX_PACKAGE_FILES = 256;
interface SelectedFile { path: string; file: File }

async function* droppedFiles(entries: FileSystemEntry[]): AsyncGenerator<SelectedFile> {
  for (const entry of entries) {
    if (entry.isFile) {
      const file = await new Promise<File>((resolve, reject) => (entry as FileSystemFileEntry).file(resolve, reject));
      yield { path: entry.fullPath.slice(1), file };
    } else if (entry.isDirectory) {
      const reader = (entry as FileSystemDirectoryEntry).createReader();
      const read = () => new Promise<FileSystemEntry[]>((resolve, reject) => reader.readEntries(resolve, reject));
      for (let batch = await read(); batch.length; batch = await read()) yield* droppedFiles(batch);
    }
  }
}

function encodeFile(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error(`无法读取 ${file.name}`));
    reader.onload = () => resolve(String(reader.result).split(',', 2)[1]);
    reader.readAsDataURL(file);
  });
}

export function WorkspaceSkillImportDialog({ spaceId, onImported, onClose }: {
  spaceId: string;
  onImported: (skill: WorkspaceSkill, enabled: boolean) => void;
  onClose: () => void;
}) {
  const titleId = useId();
  const helpId = useId();
  const dialog = useRef<HTMLDialogElement>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const folderInput = useRef<HTMLInputElement>(null);
  const uploading = useRef(false);
  const [enable, setEnable] = useState(false);
  const [busy, setBusy] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    const node = dialog.current;
    folderInput.current?.setAttribute('webkitdirectory', '');
    node?.showModal();
    return () => node?.close();
  }, []);

  const upload = async (source: Iterable<SelectedFile> | AsyncIterable<SelectedFile>) => {
    if (uploading.current) return;
    uploading.current = true;
    setBusy(true);
    setError('');
    try {
      const files = new Map<string, File>();
      let size = 0;
      for await (const { path, file } of source) {
        if (files.has(path)) throw new Error('技能包内文件名重复');
        files.set(path, file);
        size += file.size;
        if (files.size > MAX_PACKAGE_FILES) throw new Error(`技能包最多包含 ${MAX_PACKAGE_FILES} 个文件`);
        if (size > MAX_PACKAGE_BYTES) throw new Error('技能包大小不能超过 8 MB');
      }
      const first = files.entries().next().value;
      if (!first) throw new Error('请上传技能文件或包含 SKILL.md 的文件夹');
      const [path, file] = first;
      let skill: WorkspaceSkill;
      if (files.size === 1 && !path.includes('/') && /\.md$/i.test(path)) {
        if (file.size > MAX_SKILL_BYTES) throw new Error('SKILL.md 大小不能超过 24 KB');
        skill = await importSkill(spaceId, await file.text(), enable);
      } else if (files.size === 1 && !path.includes('/') && /\.zip$/i.test(path)) {
        skill = await importSkillPackage(spaceId, file, enable);
      } else {
        if (![...files.keys()].some(name => name === 'SKILL.md' || name.endsWith('/SKILL.md'))) {
          throw new Error('文件夹中缺少 SKILL.md');
        }
        const encoded = await Promise.all([...files].map(async ([name, entry]) => [name, await encodeFile(entry)] as const));
        skill = await importSkillPackage(spaceId, Object.fromEntries(encoded), enable);
      }
      onImported(skill, enable);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      uploading.current = false;
      setBusy(false);
    }
  };

  const select = (target: HTMLInputElement) => {
    const files = Array.from(target.files ?? [], file => ({ path: file.webkitRelativePath || file.name, file }));
    target.value = '';
    if (files.length) void upload(files);
  };

  const drop = (event: DragEvent) => {
    event.preventDefault();
    setDragging(false);
    const entries = Array.from(event.dataTransfer.items, item => item.webkitGetAsEntry?.())
      .filter((entry): entry is FileSystemEntry => !!entry);
    void upload(entries.length ? droppedFiles(entries) : Array.from(event.dataTransfer.files, file => ({ path: file.name, file })));
  };

  return <dialog ref={dialog} aria-labelledby={titleId} aria-describedby={helpId}
    onCancel={event => { event.preventDefault(); if (!busy) onClose(); }}
    className="fixed inset-0 m-auto max-h-[calc(100dvh-2rem)] w-[calc(100%-2rem)] max-w-md overflow-auto rounded-2xl border border-steel-200 bg-white p-0 text-steel-800 shadow-2xl backdrop:bg-steel-900/45">
    <div className="space-y-4 p-5 sm:p-6">
      <header className="flex items-center justify-between gap-3">
        <h3 id={titleId} className="text-base font-semibold text-steel-900">导入技能</h3>
        <IconButton type="button" aria-label="关闭导入技能" title="关闭" disabled={busy} onClick={onClose}>
          <X size={17} aria-hidden="true" />
        </IconButton>
      </header>
      <button type="button" disabled={busy} onClick={() => fileInput.current?.click()}
        onDragOver={event => { event.preventDefault(); if (!busy) setDragging(true); }}
        onDragLeave={() => setDragging(false)} onDrop={drop}
        className={`flex min-h-32 w-full flex-col items-center justify-center gap-3 rounded-xl border border-dashed px-4 py-6 text-sm font-medium text-brand-800 transition-colors hover:border-brand-500 hover:bg-brand-50 focus-visible:outline-brand-500 disabled:cursor-wait ${dragging ? 'border-brand-500 bg-brand-50' : 'border-steel-300 bg-steel-50/60'}`}>
        {busy ? <Spinner className="h-6 w-6" /> : <Upload size={24} className="text-brand-600" aria-hidden="true" />}
        {busy ? '正在导入技能…' : '拖拽文件夹或点击上传'}
      </button>
      <input ref={fileInput} hidden type="file" aria-label="选择 ZIP 或 Markdown 文件" accept=".zip,.md,application/zip,text/markdown"
        onChange={event => select(event.currentTarget)} />
      <input ref={folderInput} hidden type="file" multiple aria-label="选择技能文件夹" onChange={event => select(event.currentTarget)} />
      <label className="flex items-center gap-2 text-xs text-steel-700">
        <input type="checkbox" checked={enable} disabled={busy} onChange={event => setEnable(event.target.checked)} className="accent-brand-600" />
        导入后在当前空间启用
      </label>
      <div id={helpId} className="space-y-1.5 text-xs text-steel-600">
        <h4 className="font-semibold text-steel-900">文件要求</h4>
        <ul className="list-disc space-y-1 pl-4">
          <li>文件夹或 ZIP 内需包含一份 SKILL.md，技能包大小不超过 8 MB。</li>
          <li>Markdown 需包含 YAML 格式的技能名称和描述，以及技能正文。</li>
        </ul>
      </div>
      {error && <p role="alert" className="rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700">{error}</p>}
      <Button type="button" variant="ghost" size="sm" disabled={busy} onClick={() => folderInput.current?.click()}>
        <FolderOpen size={15} aria-hidden="true" /> 选择文件夹
      </Button>
    </div>
  </dialog>;
}
