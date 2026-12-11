import {
  useEffect,
  useId,
  useRef,
  useState,
  type ChangeEvent,
  type ClipboardEvent,
  type FormEvent,
  type KeyboardEvent,
} from 'react';
import { ArrowUp, FileUp, ImagePlus, Loader2, Paperclip, Square, X } from 'lucide-react';
import { Button } from '@/components/ui/Button';
import { cn } from '@/utils/cn';
import { ChatResourceMenu, ChatResourceTags, useChatResourcePicker, type ChatResource, type LoadChatResources } from './ChatResourcePicker';

interface ChatInputOptions {
  streaming: boolean;
  disabled?: boolean;
  injectedText?: string;
  onConsumeInjected?: () => void;
  onStop?: () => void;
  placeholder?: string;
  footerText?: string;
  busyText?: string;
  stopTitle?: string;
}

type Props = ChatInputOptions & (
  | { imageAttachments: true; onSubmit: (text: string, images: File[], resources: ChatResource[]) => Promise<boolean>;
      allowFileUpload?: never; loadResources?: LoadChatResources }
  | { imageAttachments?: false; onSubmit: (text: string, file: File | null) => void; allowFileUpload?: boolean }
);

const MAX_FILE_MB = 100;
const ALLOWED_EXTS = ['.csv', '.xlsx', '.parquet'];
const IMAGE_EXTS = ['.png', '.jpg', '.jpeg', '.webp', '.gif'];
const extension = (file: File) => `.${file.name.split('.').pop()?.toLowerCase()}`;

export function ChatInput(props: Props) {
  const {
    streaming,
    disabled = false,
    injectedText,
    onConsumeInjected,
    onStop,
    allowFileUpload = true,
    placeholder,
    footerText,
    busyText,
    stopTitle = '停止生成',
  } = props;
  const AttachmentIcon = props.imageAttachments ? ImagePlus : Paperclip;
  const [text, setText] = useState('');
  const [files, setFiles] = useState<File[]>([]);
  const [error, setError] = useState<string | null>(null);
  const taRef = useRef<HTMLTextAreaElement>(null);
  const resourceId = useId();
  const loadResources = props.imageAttachments ? props.loadResources : undefined;
  const picker = useChatResourcePicker(loadResources);
  const { close: closeResourceMenu } = picker;
  const resourceTrigger = !streaming && !disabled ? picker.trigger : null;

  useEffect(() => {
    if (injectedText) {
      setText(injectedText);
      closeResourceMenu();
      onConsumeInjected?.();
      requestAnimationFrame(() => taRef.current?.focus());
    }
  }, [injectedText, onConsumeInjected, closeResourceMenu]);

  // Auto-grow the textarea
  useEffect(() => {
    const ta = taRef.current;
    if (!ta) return;
    ta.style.height = 'auto';
    ta.style.height = `${Math.min(ta.scrollHeight, 200)}px`;
  }, [text]);

  const handleFileChange = (e: ChangeEvent<HTMLInputElement>) => {
    const selected = Array.from(e.target.files ?? []);
    e.target.value = '';
    setError(null);
    if (props.imageAttachments) {
      if (selected.some(file => !IMAGE_EXTS.includes(extension(file)))) {
        setError('请添加 PNG、JPEG、WebP 或 GIF 图片');
        return;
      }
      setFiles(current => [...current, ...selected]);
      return;
    }
    const f = selected[0];
    if (f) {
      if (!ALLOWED_EXTS.includes(extension(f))) {
        setError(`仅支持 ${ALLOWED_EXTS.join(' / ')} 格式`);
        return;
      }
      if (f.size > MAX_FILE_MB * 1024 * 1024) {
        setError(`文件大小不能超过 ${MAX_FILE_MB}MB`);
        return;
      }
    }
    setFiles(f ? [f] : []);
  };

  const handlePaste = (event: ClipboardEvent<HTMLTextAreaElement>) => {
    const images = Array.from(event.clipboardData.files).filter(file => IMAGE_EXTS.includes(extension(file)));
    if (images.length === 0) return;
    event.preventDefault();
    setError(null);
    setFiles(current => [...current, ...images]);
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (streaming || disabled) return;
    const trimmed = text.trim();
    if (!trimmed && files.length === 0) return;
    if (props.imageAttachments) {
      if (!await props.onSubmit(trimmed, files, picker.selected)) return;
    } else {
      props.onSubmit(trimmed, files[0] ?? null);
    }
    setText('');
    setFiles([]);
    setError(null);
    picker.clear();
  };

  const pickResource = (item: ChatResource) => {
    if (!resourceTrigger) return;
    const { start, end } = resourceTrigger;
    setText(text.slice(0, start) + text.slice(end));
    picker.select(item);
    requestAnimationFrame(() => {
      taRef.current?.focus();
      taRef.current?.setSelectionRange(start, start);
    });
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.nativeEvent.isComposing || e.keyCode === 229) return;
    if (resourceTrigger) {
      if (e.key === 'Escape') {
        e.preventDefault();
        closeResourceMenu();
        return;
      }
      if (picker.items.length && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) {
        e.preventDefault();
        const step = e.key === 'ArrowDown' ? 1 : -1;
        picker.setIndex((picker.activeIndex + step + picker.items.length) % picker.items.length);
        return;
      }
      if ((e.key === 'Enter' || e.key === 'Tab') && !e.shiftKey) {
        const active = picker.items[picker.activeIndex];
        if (active || (e.key === 'Enter' && picker.loading)) {
          e.preventDefault();
          if (active) pickResource(active);
          return;
        }
      }
    }
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      void handleSubmit(e as unknown as FormEvent);
    }
  };

  return (
    <div className="border-t border-steel-200/70 bg-white/70 backdrop-blur-md px-4 sm:px-6 lg:px-10 py-4">
      <form onSubmit={handleSubmit} className="relative mx-auto w-full max-w-3xl">
        {resourceTrigger && <ChatResourceMenu id={resourceId} trigger={resourceTrigger} items={picker.items}
          activeIndex={picker.activeIndex} setIndex={picker.setIndex} loading={picker.loading} error={picker.error} onPick={pickResource} />}
        <div
          className={cn(
            'rounded-2xl border bg-white shadow-soft transition-shadow',
            'focus-within:border-brand-300 focus-within:shadow-glow',
            error ? 'border-rose-300' : 'border-steel-200',
          )}
        >
          {picker.selected.length > 0 && <ChatResourceTags items={picker.selected} onRemove={picker.remove}
            disabled={streaming || disabled} className="max-h-32 overflow-y-auto px-3 pt-3" />}
          {files.length > 0 && (
            <div className="flex max-h-32 flex-wrap items-center gap-2 overflow-y-auto px-3 pt-3" aria-label="待发送附件">
              {files.map((file, index) => <div key={`${file.name}-${index}`} className="flex min-w-0 items-center gap-2 rounded-lg bg-steel-100 px-2.5 py-1.5 text-xs text-steel-700">
                <FileUp className="h-3.5 w-3.5 text-brand-600" />
                <span className="font-medium truncate max-w-[200px]">{file.name}</span>
                <span className="text-steel-400">
                  {(file.size / 1024).toFixed(1)} KB
                </span>
                <button
                  type="button"
                  onClick={() => setFiles(current => current.filter((_, position) => index !== position))}
                  disabled={streaming || disabled}
                  className="rounded p-1 text-steel-400 hover:bg-steel-100 hover:text-steel-700"
                  aria-label={props.imageAttachments ? `移除 ${file.name}` : '移除文件'}
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>)}
            </div>
          )}

          <div className="flex items-end gap-2 px-3 py-2.5">
            {allowFileUpload && <label
              className={cn(
                'inline-flex h-9 w-9 cursor-pointer items-center justify-center rounded-lg text-steel-500',
                'hover:bg-steel-100 hover:text-steel-700 transition-colors',
              )}
              title={props.imageAttachments ? '添加图片' : '上传 CSV / Excel / Parquet'}
            >
              <AttachmentIcon className="h-4 w-4" aria-hidden="true" />
              <input
                type="file"
                accept={(props.imageAttachments ? IMAGE_EXTS : ALLOWED_EXTS).join(',')}
                multiple={props.imageAttachments}
                aria-label={props.imageAttachments ? '添加图片' : '上传文件'}
                onChange={handleFileChange}
                className="hidden"
                disabled={streaming || disabled}
              />
            </label>}

            <textarea
              ref={taRef}
              value={text}
              onChange={event => { setText(event.currentTarget.value); picker.update(event.currentTarget); }}
              onSelect={resourceTrigger ? event => picker.update(event.currentTarget) : undefined}
              onClick={loadResources ? event => picker.update(event.currentTarget) : undefined}
              onBlur={loadResources ? closeResourceMenu : undefined}
              onKeyDown={handleKeyDown}
              aria-autocomplete={loadResources ? 'list' : undefined}
              aria-controls={resourceTrigger ? resourceId : undefined}
              aria-activedescendant={resourceTrigger && picker.items.length ? `${resourceId}-${picker.activeIndex}` : undefined}
              onPaste={props.imageAttachments ? handlePaste : undefined}
              rows={1}
              placeholder={streaming ? '智能体正在思考…' : (placeholder ?? '描述你的分析需求，回车发送，Shift+Enter 换行')}
              disabled={streaming || disabled}
              className={cn(
                'flex-1 resize-none bg-transparent text-sm text-steel-900 placeholder:text-steel-400',
                'max-h-[200px] focus:outline-none disabled:opacity-60',
              )}
            />

            {streaming ? (
              <Button
                type="button"
                variant="danger"
                size="icon"
                onClick={onStop}
                title={stopTitle}
                aria-label={stopTitle}
                className="h-9 w-9"
              >
                <Square className="h-4 w-4" fill="currentColor" />
              </Button>
            ) : (
              <Button
                type="submit"
                size="icon"
                disabled={disabled || (!text.trim() && files.length === 0)}
                title="发送"
                className="h-9 w-9"
              >
                <ArrowUp className="h-4 w-4" />
              </Button>
            )}
          </div>
        </div>

        <div className="mt-2 flex h-5 items-center justify-between text-[11px]">
          <span className="text-rose-500">{error}</span>
          <span className="text-steel-400">
            {streaming ? (
              <span className="inline-flex items-center gap-1.5 text-brand-600">
                <Loader2 className="h-3 w-3 animate-spin" />
                {busyText ?? '流式输出中'}
              </span>
            ) : (
              <span className={loadResources ? 'inline' : 'hidden sm:inline'}>
                {footerText ?? '支持自然语言提问 · 数据文件可选 · 关键决策将弹出人工确认'}
              </span>
            )}
          </span>
        </div>
      </form>
    </div>
  );
}
