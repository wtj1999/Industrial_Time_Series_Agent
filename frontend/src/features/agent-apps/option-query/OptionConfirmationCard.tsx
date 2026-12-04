import { useState } from 'react';
import { Check, ChevronLeft, ChevronRight, Filter } from 'lucide-react';
import { Button } from '@/components/ui/Button';
import { genId } from '@/utils/format';
import { toggleMatchingOptions } from './selection';
import type { OptionPrompt } from './types';

interface Props {
  response: OptionPrompt;
  disabled: boolean;
  submitted: boolean;
  expired: boolean;
  onSubmit: (ids: string[]) => void;
}

export function OptionConfirmationCard({ response, disabled, submitted, expired, onSubmit }: Props) {
  const confirm = response.confirm;
  const single = confirm.selection_mode === 'single';
  const [inputName] = useState(() => genId());
  const [initialSelected] = useState(() => {
    const candidates = confirm.preselect?.length
      ? confirm.preselect
      : confirm.options.filter(option => option.selected).map(option => option.id);
    const valid = new Set(confirm.options.map(option => option.id));
    const ids = [...new Set(candidates.filter(id => valid.has(id)))];
    return single ? ids.slice(0, 1) : ids;
  });
  const [selected, setSelected] = useState(initialSelected);
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(0);

  const defaults = new Set(initialSelected);
  const keyword = search.trim().toLowerCase();
  const options = [
    ...confirm.options.filter(option => defaults.has(option.id)),
    ...confirm.options.filter(option => !defaults.has(option.id)),
  ].filter(option => `${option.label} ${option.detail ?? ''}`.toLowerCase().includes(keyword));
  const matching = new Set(options.map(option => option.id));
  const allMatchingSelected = matching.size > 0 && options.every(option => selected.includes(option.id));
  const hiddenSelected = selected.filter(id => !matching.has(id)).length;
  const pageSize = Math.max(1, Math.min(100, confirm.page_size ?? 10));
  const pageCount = Math.max(1, Math.ceil(options.length / pageSize));
  const visible = options.slice(page * pageSize, (page + 1) * pageSize);
  const shownCount = confirm.shown_count ?? confirm.options.length;
  const truncated = (confirm.total_count ?? shownCount) > shownCount;
  const fallback = single ? '请选择一个检验类型。' : '可选择多项，不勾选时查询当前层全部候选。';

  function toggle(id: string) {
    if (single) {
      setSelected([id]);
      return;
    }
    setSelected(current => current.includes(id) ? current.filter(value => value !== id) : [...current, id]);
  }

  return (
    <section className="overflow-hidden rounded-2xl border border-brand-200 bg-white shadow-soft">
      <div className="flex items-center gap-3 border-b border-steel-200 bg-gradient-to-r from-brand-50/70 to-transparent px-4 py-3">
        <span className="rounded-lg bg-brand-600 p-2 text-white"><Filter size={16} /></span>
        <h3 className="text-sm font-semibold text-steel-900">{single ? '选择检验类型' : '选择查询范围'}</h3>
        <span className="ml-auto text-[10px] text-steel-500">{expired ? '已失效' : submitted ? '已提交' : '等待你的输入'}</span>
      </div>
      <div className="space-y-4 p-4 sm:p-5">
        <p className="rounded-xl border border-sky-200 bg-sky-50 px-3 py-2.5 text-xs leading-5 text-steel-700">{response.message || fallback}</p>
        <p className="text-[11px] leading-5 text-steel-500">
          {confirm.options.length} 个候选{truncated && `（服务共有 ${confirm.total_count} 项）`}
          {truncated && !single && ' · 不勾选将查询当前层全部候选'}
        </p>
        <div className="flex items-center gap-3">
          <input
            aria-label={single ? '搜索检验类型' : '搜索路线或参数'}
            value={search}
            onChange={event => { setSearch(event.target.value); setPage(0); }}
            disabled={disabled}
            placeholder="搜索候选名称或来源"
            className="h-9 min-w-0 flex-1 rounded-lg border border-steel-200 px-3 text-xs"
          />
          {!single && (
            <button
              type="button"
              disabled={disabled || matching.size === 0}
              className="shrink-0 text-xs text-brand-700 disabled:opacity-50"
              onClick={() => setSelected(current => toggleMatchingOptions(current, [...matching]))}
            >
              {allMatchingSelected ? '取消全选' : keyword ? '全选筛选结果' : '全选展示项'}
            </button>
          )}
        </div>
        {keyword && (
          <p className="text-[11px] leading-5 text-steel-500">
            匹配 {options.length} 项。{!single && '全选包含所有匹配页。'}
            {hiddenSelected > 0 && `有 ${hiddenSelected} 项选中项不在当前搜索结果中。`}
          </p>
        )}
        <div className="grid gap-2 sm:grid-cols-2">
          {visible.map(option => {
            const checked = selected.includes(option.id);
            return (
              <label
                key={option.id}
                className={`flex min-w-0 items-start gap-2 rounded-xl border px-3 py-3 text-xs ${checked ? 'border-brand-300 bg-brand-50' : 'border-steel-200 bg-white'} ${disabled ? 'opacity-60' : 'cursor-pointer'}`}
              >
                <input
                  type={single ? 'radio' : 'checkbox'}
                  name={`selection-${inputName}`}
                  checked={checked}
                  disabled={disabled}
                  onChange={() => toggle(option.id)}
                />
                <span className="min-w-0 break-words">
                  <span className="block font-medium text-steel-800">{option.label}</span>
                  {option.detail && <span className="mt-1 block text-[11px] text-steel-500">{option.detail}</span>}
                </span>
              </label>
            );
          })}
        </div>
        {visible.length === 0 && <p className="text-xs text-steel-500">暂无匹配选项</p>}
        {pageCount > 1 && (
          <div className="flex items-center justify-end gap-2 text-xs text-steel-500">
            <Button type="button" variant="secondary" size="icon" aria-label="上一页选项" disabled={page === 0} onClick={() => setPage(value => value - 1)}><ChevronLeft size={16} /></Button>
            <span>{page + 1} / {pageCount}</span>
            <Button type="button" variant="secondary" size="icon" aria-label="下一页选项" disabled={page + 1 >= pageCount} onClick={() => setPage(value => value + 1)}><ChevronRight size={16} /></Button>
          </div>
        )}
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-steel-100 pt-3">
          <p className="text-[11px] text-steel-500">
            {selected.length ? `已选择 ${selected.length} 项` : single ? '请选择一项后继续' : '未勾选，默认查询当前层全部候选'}
          </p>
          <Button type="button" disabled={disabled || single && selected.length !== 1} onClick={() => onSubmit(selected)}>
            <Check size={15} />{single ? '确认检验类型' : selected.length ? '确认所选项' : '查询当前层全部'}
          </Button>
        </div>
      </div>
    </section>
  );
}
