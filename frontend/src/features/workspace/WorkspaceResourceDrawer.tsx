import { useEffect, useId, useRef, type ReactNode } from 'react';
import { X } from 'lucide-react';
import { IconButton } from '@/components/ui/IconButton';

export function WorkspaceResourceDrawer({ title, subtitle, busy, footer, onClose, children }: {
  title: string;
  subtitle?: string;
  busy?: boolean;
  footer?: ReactNode;
  onClose: () => void;
  children: ReactNode;
}) {
  const titleId = useId();
  const dialog = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const node = dialog.current;
    node?.showModal();
    return () => node?.close();
  }, []);

  return (
    <dialog ref={dialog} aria-labelledby={titleId}
      onCancel={event => { event.preventDefault(); if (!busy) onClose(); }}
      className="fixed inset-y-0 left-auto right-0 m-0 h-[100dvh] max-h-none w-full max-w-xl overflow-hidden border-l border-steel-200 bg-white p-0 text-steel-800 shadow-2xl backdrop:bg-steel-900/45">
      <div className="flex h-full flex-col">
        <header className="flex shrink-0 items-center justify-between gap-3 border-b border-steel-100 bg-gradient-to-r from-brand-50/80 to-white px-4 py-3 sm:px-5">
          <div className="min-w-0">
            <h3 id={titleId} className="break-words text-base font-semibold">{title}</h3>
            {subtitle && <p className="mt-1 text-xs text-steel-500">{subtitle}</p>}
          </div>
          <IconButton type="button" title="关闭详情" aria-label="关闭详情" className="shrink-0" disabled={busy} onClick={onClose}>
            <X size={18} aria-hidden="true" />
          </IconButton>
        </header>
        <div className="min-h-0 flex-1 overflow-auto px-4 py-4 sm:px-5">{children}</div>
        {footer && <footer className="flex shrink-0 flex-wrap items-center justify-end gap-2 border-t border-steel-100 px-4 py-3 sm:px-5">
          {footer}
        </footer>}
      </div>
    </dialog>
  );
}
