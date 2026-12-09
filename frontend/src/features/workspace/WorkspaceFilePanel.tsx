import { useEffect, useMemo, useRef, useState } from 'react';
import { ChevronRight, Download, FileText, Folder, FolderOpen, Image as ImageIcon, RefreshCw, Upload, X } from 'lucide-react';
import { Button } from '@/components/ui/Button';
import { IconButton } from '@/components/ui/IconButton';
import { Spinner } from '@/components/ui/Spinner';
import { downloadFile, errorMessage, previewFile, type WorkspaceFile, type WorkspacePreview } from './api';
import { WorkspaceImage } from './WorkspaceImage';
import { isWorkspaceImage } from './workspaceImages';

function fileSize(size: number) {
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${(size / (1024 * 1024)).toFixed(1)} MB`;
}

interface FileDirectory {
  folders: Map<string, FileDirectory>;
  files: WorkspaceFile[];
}

function buildFileTree(files: WorkspaceFile[]): FileDirectory {
  const root: FileDirectory = { folders: new Map(), files: [] };
  const sortedFiles = [...files].sort((left, right) => left.path.localeCompare(right.path));
  for (const file of sortedFiles) {
    let directory = root;
    for (const name of file.path.split('/').slice(0, -1)) {
      let folder = directory.folders.get(name);
      if (!folder) {
        folder = { folders: new Map(), files: [] };
        directory.folders.set(name, folder);
      }
      directory = folder;
    }
    directory.files.push(file);
  }
  return root;
}

function FileTree({ directory, selected, onSelect, onDownload, depth = 0 }: {
  directory: FileDirectory;
  selected: string | null;
  onSelect: (path: string) => void;
  onDownload: (path: string) => void;
  depth?: number;
}) {
  const indent = { paddingInlineStart: 8 + Math.min(depth, 6) * 12 };

  return <ul className="space-y-1">
    {[...directory.folders].map(([name, folder]) => (
      <li key={name}>
        <details className="[&[open]>summary>svg:first-child]:rotate-90">
          <summary title={name} style={indent}
            className="flex cursor-pointer list-none items-center gap-2 rounded-lg px-2 py-2 text-xs font-medium text-steel-800 hover:bg-steel-50 focus-visible:outline-brand-500 [&::-webkit-details-marker]:hidden">
            <ChevronRight size={14} className="shrink-0 text-steel-500 motion-safe:transition-transform" aria-hidden="true" />
            <Folder size={16} className="shrink-0 text-brand-600" aria-hidden="true" />
            <span className="truncate">{name}</span>
          </summary>
          <FileTree directory={folder} selected={selected} onSelect={onSelect} onDownload={onDownload} depth={depth + 1} />
        </details>
      </li>
    ))}
    {directory.files.map(file => {
      const FileIcon = isWorkspaceImage(file.path) ? ImageIcon : FileText;
      const name = file.path.slice(file.path.lastIndexOf('/') + 1);
      return (
        <li key={file.path} className="flex items-center gap-1 rounded-lg border border-transparent hover:border-steel-200 hover:bg-steel-50">
          <button type="button" onClick={() => onSelect(file.path)} title={file.path} style={indent}
            aria-pressed={selected === file.path}
            className="flex min-w-0 flex-1 items-center gap-2 rounded-lg px-2 py-2 text-left focus-visible:outline-brand-500 aria-pressed:bg-brand-50">
            <FileIcon size={16} className="shrink-0 text-steel-500" aria-hidden="true" />
            <span className="min-w-0">
              <span className="block truncate text-xs font-medium text-steel-800">{name}</span>
              <span className="text-[11px] text-steel-500">{fileSize(file.size)}</span>
            </span>
          </button>
          <IconButton title={`下载 ${file.path}`} aria-label={`下载 ${file.path}`} onClick={() => onDownload(file.path)}>
            <Download size={15} />
          </IconButton>
        </li>
      );
    })}
  </ul>;
}

export function WorkspaceFilePanel({ id, files, revision, busy, uploading, onUpload, onRefresh, className }: {
  id: string;
  files: WorkspaceFile[];
  revision: string;
  busy: boolean;
  uploading: boolean;
  onUpload: (file: File) => void;
  onRefresh: () => void;
  className: string;
}) {
  const inputRef = useRef<HTMLInputElement>(null);
  const previewRef = useRef<HTMLElement>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [preview, setPreview] = useState<WorkspacePreview | null>(null);
  const [error, setError] = useState('');
  const fileTree = useMemo(() => buildFileTree(files), [files]);
  const selectedImage = selected !== null && isWorkspaceImage(selected);

  useEffect(() => {
    setPreview(null);
    setError('');
    if (!selected) return;
    if (!files.some(file => file.path === selected)) {
      setSelected(null);
      return;
    }
    if (selectedImage) return;
    const controller = new AbortController();
    previewFile(id, selected, controller.signal).then(setPreview).catch((err) => {
      if (!controller.signal.aborted) setError(errorMessage(err));
    });
    return () => controller.abort();
  }, [files, id, selected, selectedImage]);

  useEffect(() => {
    if (selectedImage) previewRef.current?.scrollIntoView({ block: 'nearest' });
  }, [selected, selectedImage]);

  const download = (path: string) => {
    setError('');
    void downloadFile(id, path).catch((err) => setError(errorMessage(err)));
  };

  return (
    <aside className={`${className} surface min-h-0 min-w-0 flex-col overflow-hidden`} aria-label="工作区文件">
      <div className="flex items-center justify-between gap-2 border-b border-steel-100 px-4 py-3">
        <h2 className="flex items-center gap-2 text-sm font-semibold text-steel-800">
          <FolderOpen size={17} className="text-brand-600" aria-hidden="true" /> 工作区文件
        </h2>
        <div className="flex items-center gap-1">
          <IconButton title="刷新文件" aria-label="刷新文件" onClick={onRefresh} disabled={busy}><RefreshCw size={15} /></IconButton>
          <Button size="sm" variant="secondary" loading={uploading} disabled={busy} onClick={() => inputRef.current?.click()}>
            <Upload size={14} /> 上传
          </Button>
          <input ref={inputRef} type="file" hidden aria-label="上传工作区文件" onChange={(event) => {
            const file = event.target.files?.[0];
            event.target.value = '';
            if (file) onUpload(file);
          }} />
        </div>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto px-3 py-3">
        {error && <p role="alert" className="mb-2 break-words px-2 text-xs text-rose-600">{error}</p>}
        {files.length === 0 ? (
          <div className="m-1 rounded-xl border border-dashed border-steel-200 bg-steel-50/60 px-4 py-6 text-center">
            <FolderOpen size={22} className="mx-auto text-steel-400" aria-hidden="true" />
            <p className="mt-2 text-xs text-steel-600">上传数据或脚本，执行产物也会显示在这里。</p>
          </div>
        ) : (
          <FileTree directory={fileTree} selected={selected} onSelect={setSelected} onDownload={download} />
        )}
        {selected && (
          <section ref={previewRef} className="mt-3 rounded-xl border border-steel-200 bg-steel-50" aria-label="文件预览">
            <div className="flex items-center justify-between gap-2 px-3 py-1.5">
              <h3 className="min-w-0 truncate text-xs font-medium text-steel-700" title={selected}>{selected}</h3>
              <IconButton title="关闭预览" aria-label="关闭预览" onClick={() => setSelected(null)}><X size={15} /></IconButton>
            </div>
            {selectedImage ? (
              <div className="px-2 pb-2"><WorkspaceImage key={selected} id={id} path={selected} revision={revision} caption={false} /></div>
            ) : (
              <>
                {preview?.text != null && (
                  <pre className="max-h-64 overflow-auto border-t border-steel-200 bg-white px-3 py-3 text-xs text-steel-700">{preview.text || '空文件'}</pre>
                )}
                {preview?.truncated && <p className="px-3 py-2 text-[11px] text-steel-500">预览已截断。下载可查看完整内容。</p>}
                {preview?.text === null && <p className="px-3 pb-3 text-xs text-steel-500">下载此文件以查看内容。</p>}
                {!preview && !error && <div className="px-3 pb-3"><Spinner className="h-4 w-4" label="读取预览…" /></div>}
              </>
            )}
          </section>
        )}
      </div>
    </aside>
  );
}
