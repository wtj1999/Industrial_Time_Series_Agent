import { useCallback, useEffect, useRef, useState } from 'react';
import { BookOpen, Bot, Sparkles, X } from 'lucide-react';
import { Badge } from '@/components/ui/Badge';
import { cn } from '@/utils/cn';

const RESOURCE_TYPES = {
  skill: { label: '技能', icon: Sparkles, trigger: '/' },
  knowledge: { label: '知识库', icon: BookOpen, trigger: '/' },
  subagent: { label: '子智能体', icon: Bot, trigger: '@' },
} as const;

export interface ChatResourceRef {
  kind: keyof typeof RESOURCE_TYPES;
  id: string;
}

export interface ChatResource extends ChatResourceRef {
  title: string;
  description?: string;
}

export type LoadChatResources = (signal: AbortSignal) => Promise<ChatResource[]>;

interface ResourceTrigger {
  symbol: '/' | '@';
  query: string;
  start: number;
  end: number;
}

function triggerAtCursor(input: HTMLTextAreaElement): ResourceTrigger | null {
  const cursor = input.selectionStart;
  if (cursor !== input.selectionEnd) return null;
  const match = /(?:^|[\s(（\[【，。；：！？、])([/@／＠])([^\s/@／＠\\]*)$/u.exec(input.value.slice(0, cursor));
  if (!match) return null;
  const suffix = input.value.slice(cursor).match(/^\S*/u)?.[0] ?? '';
  if (/[/@／＠\\]/u.test(suffix)) return null;
  const [, marker, query] = match;
  return { symbol: marker === '@' || marker === '＠' ? '@' : '/', query, start: cursor - query.length - 1, end: cursor };
}

const resourceKey = ({ kind, id }: ChatResourceRef) => `${kind}:${id}`;

export function useChatResourcePicker(load: LoadChatResources | undefined) {
  const [trigger, setTrigger] = useState<ResourceTrigger | null>(null);
  const [catalog, setCatalog] = useState<ChatResource[] | null>(null);
  const [error, setError] = useState('');
  const [index, setIndex] = useState(0);
  const [selected, setSelected] = useState<ChatResource[]>([]);
  const open = Boolean(load && trigger);

  useEffect(() => {
    if (!open || !load) return;
    const controller = new AbortController();
    setCatalog(null);
    setError('');
    void load(controller.signal).then(resources => {
      if (!controller.signal.aborted) setCatalog(resources);
    }).catch(err => {
      if (!controller.signal.aborted) setError(err instanceof Error ? err.message : '专家资源加载失败');
    });
    return () => controller.abort();
  }, [load, open]);

  const close = useCallback(() => {
    setTrigger(null);
    setCatalog(null);
    setError('');
  }, []);

  const update = (input: HTMLTextAreaElement) => {
    if (!load) return;
    const next = triggerAtCursor(input);
    if (!next) close();
    else if (!trigger || next.start !== trigger.start || next.end !== trigger.end || next.symbol !== trigger.symbol || next.query !== trigger.query) {
      setTrigger(next);
      setIndex(0);
    }
  };

  const keys = new Set(selected.map(resourceKey));
  const query = trigger?.query.toLowerCase() ?? '';
  const items = open ? (catalog ?? []).filter(item => RESOURCE_TYPES[item.kind].trigger === trigger?.symbol
    && !keys.has(resourceKey(item)) && [item.title, item.id, item.description ?? ''].some(value => value.toLowerCase().includes(query))) : [];
  const activeIndex = Math.min(index, Math.max(0, items.length - 1));

  const select = (item: ChatResource) => {
    setSelected(previous => previous.some(other => resourceKey(other) === resourceKey(item)) ? previous : [...previous, item]);
    close();
  };
  const remove = (item: ChatResource) => setSelected(previous => previous.filter(other => resourceKey(other) !== resourceKey(item)));
  const clear = () => { setSelected([]); close(); };
  return { trigger: open ? trigger : null, items, activeIndex, setIndex, selected, select, remove, clear, close, update,
    loading: open && catalog === null && !error, error };
}

export function ChatResourceMenu({ id, trigger, items, activeIndex, setIndex, loading, error, onPick }: {
  id: string;
  trigger: ResourceTrigger;
  items: ChatResource[];
  activeIndex: number;
  setIndex: (index: number) => void;
  loading: boolean;
  error: string;
  onPick: (item: ChatResource) => void;
}) {
  const list = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const container = list.current;
    const selected = container?.querySelector('[aria-selected="true"]');
    if (!container || !selected) return;
    const bounds = container.getBoundingClientRect();
    const option = selected.getBoundingClientRect();
    if (option.top < bounds.top) container.scrollTop += option.top - bounds.top;
    else if (option.bottom > bounds.bottom) container.scrollTop += option.bottom - bounds.bottom;
  }, [activeIndex, items.length]);

  const menuLabel = trigger.symbol === '@' ? '选择子智能体' : '选择技能或知识库';
  const rows = items.map((item, index) => ({ item, index }));
  return <div className="absolute bottom-full left-0 right-0 z-20 mb-2 max-w-md overflow-hidden rounded-xl border border-steel-200 bg-white shadow-lg">
    {loading || error || !items.length ? <p id={id} role="status" className="px-3 py-2.5 text-xs text-steel-600">
      {loading ? '正在加载专家资源…' : error || (trigger.query ? '没有匹配的资源。' : `当前专家暂无可选${trigger.symbol === '@' ? '子智能体' : '技能或知识库'}。`)}
    </p> : <div id={id} ref={list} role="listbox" aria-label={menuLabel}
      className="max-h-[min(17rem,35dvh)] overflow-y-auto overscroll-contain p-1">
      {Object.entries(RESOURCE_TYPES).map(([kind, { label, icon: Icon }]) => {
        const group = rows.filter(({ item }) => item.kind === kind);
        if (!group.length) return null;
        return <div key={kind} role="group" aria-label={label}>
          <div aria-hidden="true" className="px-2.5 pb-1 pt-1.5 text-[11px] font-medium text-steel-500">{label}</div>
          {group.map(({ item, index }) => <button key={item.id} id={`${id}-${index}`} type="button" role="option" tabIndex={-1}
            aria-selected={index === activeIndex} onMouseEnter={() => setIndex(index)} onMouseDown={event => event.preventDefault()}
            onClick={() => onPick(item)}
            className="flex w-full items-start gap-2 rounded-lg px-2.5 py-2 text-left text-steel-800 aria-selected:bg-brand-50 aria-selected:text-brand-800">
            <Icon size={15} className="mt-0.5 shrink-0 text-brand-600" aria-hidden="true" />
            <span className="min-w-0">
              <span className="block truncate text-xs font-medium">{item.title}</span>
              {item.description && <span className="block truncate text-[11px] text-steel-500">{item.description}</span>}
            </span>
          </button>)}
        </div>;
      })}
    </div>}
  </div>;
}

export function ChatResourceTags({ items, className, disabled, onRemove }: {
  items: ChatResource[];
  className?: string;
  disabled?: boolean;
  onRemove?: (item: ChatResource) => void;
}) {
  return <ul aria-label={onRemove ? '本轮选用资源' : '消息选用资源'} className={cn('flex flex-wrap gap-1.5', className)}>
    {items.map(item => {
      const { icon: Icon, label } = RESOURCE_TYPES[item.kind];
      return <li key={resourceKey(item)} className="min-w-0 max-w-full">
        <Badge tone="brand" title={`${label} ${item.title}`} className="max-w-full">
          <Icon size={13} className="shrink-0" aria-hidden="true" />
          <span className="truncate">{item.title}</span>
          {onRemove && <button type="button" aria-label={`移除${label} ${item.title}`} disabled={disabled}
            onClick={() => onRemove(item)} className="shrink-0 rounded p-0.5 text-brand-700 hover:bg-brand-100 focus-visible:outline-brand-500">
            <X size={13} aria-hidden="true" />
          </button>}
        </Badge>
      </li>;
    })}
  </ul>;
}
