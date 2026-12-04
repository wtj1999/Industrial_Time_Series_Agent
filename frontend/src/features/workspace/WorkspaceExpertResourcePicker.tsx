import { useEffect, useRef, useState } from 'react';
import { Plus, Search } from 'lucide-react';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Spinner } from '@/components/ui/Spinner';
import {
  errorMessage, listExpertSkills, listExpertSubagents, listImportedExpertSkills, readExpertProfile,
  readExpertSkill, readExpertSubagent, readImportedExpertSkill,
  type WorkspaceExpertProfile, type WorkspaceExpertSkillFile, type WorkspaceSubagentFile,
} from './api';
import { WorkspaceResourceDrawer } from './WorkspaceResourceDrawer';

type Resource = WorkspaceExpertSkillFile | WorkspaceSubagentFile;
export type ExpertResourceKind = 'skills' | 'subagents';
interface Entry {
  id: string;
  title: string;
  description?: string;
  category?: string;
  availability?: 'available' | 'reference';
  file?: WorkspaceExpertSkillFile;
  space_id?: string;
  space_title?: string;
}

const IMPORTED_SOURCE = 'imported-skills';
const entryKey = (item: Entry) => item.space_id ? `${item.space_id}/${item.id}` : item.id;

export function WorkspaceExpertResourcePicker({ kind, profiles, selected, onPick, onClose }: {
  kind: ExpertResourceKind;
  profiles: Pick<WorkspaceExpertProfile, 'id' | 'title'>[];
  selected: string[];
  onPick: (file: Resource) => void;
  onClose: () => void;
}) {
  const skills = kind === 'skills';
  const title = skills ? '添加技能' : '添加子智能体';
  const [items, setItems] = useState<Entry[] | null>(null);
  const [source, setSource] = useState('');
  const [query, setQuery] = useState('');
  const [category, setCategory] = useState('');
  const [attempt, setAttempt] = useState(0);
  const [adding, setAdding] = useState('');
  const [error, setError] = useState('');
  const selection = useRef<AbortController | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    setItems(null);
    setError('');
    let request: Promise<Entry[]>;
    if (!skills) request = listExpertSubagents(controller.signal);
    else if (source === IMPORTED_SOURCE) request = listImportedExpertSkills(controller.signal);
    else if (!source) request = listExpertSkills(controller.signal);
    else {
      request = readExpertProfile(source, controller.signal).then(profile => (profile.workspace?.skills ?? []).map(file => ({
        id: file.id, title: file.title, file, availability: file.reference_reason ? 'reference' : 'available',
      })));
    }
    void request.then(result => {
      if (!controller.signal.aborted) setItems(result);
    }).catch(err => {
      if (!controller.signal.aborted) setError(errorMessage(err));
    });
    return () => controller.abort();
  }, [skills, source, attempt]);

  useEffect(() => () => selection.current?.abort(), []);

  const pick = async (item: Entry) => {
    if (selection.current || selected.includes(item.id)) return;
    const controller = new AbortController();
    selection.current = controller;
    setAdding(entryKey(item));
    setError('');
    try {
      let file: Resource;
      if (item.file) file = item.file;
      else if (item.space_id) file = await readImportedExpertSkill(item.space_id, item.id, controller.signal);
      else if (skills) file = await readExpertSkill(item.id, controller.signal);
      else file = await readExpertSubagent(item.id, controller.signal);
      if (!controller.signal.aborted) onPick(file);
    } catch (err) {
      if (!controller.signal.aborted) setError(errorMessage(err));
    } finally {
      selection.current = null;
      if (!controller.signal.aborted) setAdding('');
    }
  };

  const categories = [...new Set(items?.map(item => item.category ?? '').filter(Boolean))].sort((a, b) => a.localeCompare(b, 'zh-CN'));
  const needle = query.trim().toLowerCase();
  const visible = items?.filter(item => (!category || item.category === category)
    && [item.id, item.title, item.description ?? '', item.space_title ?? ''].some(value => value.toLowerCase().includes(needle)));
  const selectClass = 'rounded-lg border border-steel-200 bg-white px-2 py-2 text-xs text-steel-700';

  return <WorkspaceResourceDrawer title={title} busy={!!adding} onClose={onClose} footer={
    <Button type="button" size="sm" disabled={!!adding} onClick={onClose}>完成</Button>
  }>
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        {skills && <select value={source} aria-label="技能来源" disabled={!!adding} className={selectClass}
          onChange={event => { setSource(event.target.value); setCategory(''); setQuery(''); }}>
          <option value="">平台技能库</option>
          <option value={IMPORTED_SOURCE}>我导入的技能</option>
          {profiles.map(profile => <option key={profile.id} value={profile.id}>从「{profile.title}」复制</option>)}
        </select>}
        {categories.length > 0 && <select value={category} aria-label="目录分类" className={selectClass}
          onChange={event => setCategory(event.target.value)}>
          <option value="">全部分类</option>
          {categories.map(item => <option key={item} value={item}>{item}</option>)}
        </select>}
        <label className="flex min-w-[135px] flex-1 items-center gap-2 rounded-lg border border-steel-200 px-2.5 py-2 text-xs text-steel-500 focus-within:border-brand-500">
          <Search size={14} aria-hidden="true" />
          <input value={query} onChange={event => setQuery(event.target.value)}
            aria-label={skills ? '搜索技能' : '搜索子智能体'} placeholder="搜索名称或用途" className="w-full bg-transparent text-steel-800 outline-none" />
        </label>
      </div>
      {error && <div role="alert" className="flex flex-wrap items-center gap-2 rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700">
        {error}
        {!items && <Button type="button" variant="secondary" size="sm" onClick={() => setAttempt(value => value + 1)}>重试</Button>}
      </div>}
      {!items && !error && <div className="grid h-28 place-items-center"><Spinner className="h-5 w-5" label="加载目录" /></div>}
      {visible && (visible.length ? <ul className="divide-y divide-steel-100 rounded-xl border border-steel-200">
        {visible.map(item => <li key={entryKey(item)} className="flex items-start gap-2 p-3">
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-1.5">
              <h4 className="break-words text-sm font-semibold text-steel-800">{item.title}</h4>
              {item.availability === 'reference' && <Badge>仅参考</Badge>}
            </div>
            <p className="break-words text-[11px] text-steel-500">{[item.space_title, item.category, item.id].filter(Boolean).join(' · ')}</p>
            {item.description && <p className="mt-1 line-clamp-2 break-words text-xs leading-5 text-steel-600">{item.description}</p>}
          </div>
          <Button type="button" size="sm" variant="subtle" disabled={!!adding || selected.includes(item.id)}
            loading={adding === entryKey(item)} aria-label={`添加 ${item.title}`} onClick={() => void pick(item)}>
            {selected.includes(item.id) ? '已添加' : <><Plus size={14} aria-hidden="true" />添加</>}
          </Button>
        </li>)}
      </ul> : <p className="rounded-xl border border-dashed border-steel-200 p-4 text-center text-sm text-steel-500">
        {query.trim() || category ? '没有找到符合条件的条目。' : '这里暂无可选条目。'}
      </p>)}
    </div>
  </WorkspaceResourceDrawer>;
}
