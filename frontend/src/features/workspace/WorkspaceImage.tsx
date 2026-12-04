import { useEffect, useRef, useState } from 'react';
import { Maximize2, X } from 'lucide-react';
import { IconButton } from '@/components/ui/IconButton';
import { Spinner } from '@/components/ui/Spinner';
import { errorMessage } from './api';
import { readWorkspaceImage } from './workspaceImages';

export function WorkspaceImage({ id, path, revision, caption = true }: {
  id: string;
  path: string;
  revision: string;
  caption?: boolean;
}) {
  const figure = useRef<HTMLElement>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const [visible, setVisible] = useState(false);
  const [src, setSrc] = useState('');
  const [error, setError] = useState('');
  const name = path.slice(path.lastIndexOf('/') + 1);

  useEffect(() => {
    const node = figure.current;
    if (!node || typeof IntersectionObserver === 'undefined') {
      setVisible(true);
      return;
    }
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) {
        setVisible(true);
        observer.disconnect();
      }
    }, { rootMargin: '160px' });
    observer.observe(node);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    if (!visible) return;
    setSrc('');
    setError('');
    const controller = new AbortController();
    let url = '';
    void readWorkspaceImage(id, path, controller.signal).then(blob => {
      if (controller.signal.aborted) return;
      url = URL.createObjectURL(blob);
      setSrc(url);
    }).catch(err => {
      if (!controller.signal.aborted) setError(errorMessage(err));
    });
    return () => {
      controller.abort();
      if (url) URL.revokeObjectURL(url);
    };
  }, [id, path, revision, visible]);

  return (
    <figure ref={figure} className="overflow-hidden rounded-xl border border-steel-200 bg-white">
      {error ? <p role="status" className="px-3 py-4 text-xs text-steel-600">{error}</p> : src ? (
        <>
          <button type="button" aria-label={`放大查看 ${name}`} onClick={() => dialog.current?.showModal()}
            className="relative block w-full cursor-zoom-in focus-visible:outline focus-visible:-outline-offset-2 focus-visible:outline-brand-500">
            <img src={src} alt={name} decoding="async" className="block max-h-[560px] w-full object-contain"
              onError={() => setError('无法预览这张图片，可下载查看原文件')} />
            <span className="absolute right-2 top-2 rounded-lg border border-steel-200 bg-white/90 p-2 text-steel-600" aria-hidden="true"><Maximize2 size={15} /></span>
          </button>
          <dialog ref={dialog} aria-label={`图片预览 ${name}`}
            className="m-auto max-h-[92vh] w-[92vw] max-w-6xl overflow-auto rounded-2xl border border-steel-200 bg-white shadow-2xl backdrop:bg-steel-950/60">
            <header className="sticky top-0 flex items-center justify-between gap-2 border-b border-steel-100 bg-white px-4 py-1.5">
              <h3 title={path} className="min-w-0 truncate text-sm font-semibold text-steel-800">{name}</h3>
              <IconButton autoFocus title="关闭大图" aria-label="关闭大图" onClick={() => dialog.current?.close()}><X size={18} /></IconButton>
            </header>
            <img src={src} alt={name} className="mx-auto block h-auto max-w-full" />
          </dialog>
        </>
      ) : <div className="grid min-h-24 place-items-center">{visible && <Spinner className="h-4 w-4" label="读取图片…" />}</div>}
      {caption && <figcaption className="break-all border-t border-steel-100 px-3 py-2 text-xs text-steel-500">{path}</figcaption>}
    </figure>
  );
}
