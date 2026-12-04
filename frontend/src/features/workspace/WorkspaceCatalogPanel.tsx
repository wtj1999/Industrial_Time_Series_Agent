import { useRef, useState, type ReactNode } from 'react';
import { BookOpen, Bot, Check, Info, Pencil, Plus, Search, Trash2, Upload } from 'lucide-react';
import { Button } from '@/components/ui/Button';
import { IconButton } from '@/components/ui/IconButton';
import { Spinner } from '@/components/ui/Spinner';
import {
  errorMessage, readCollaboration, removeExpert, removeSkill, saveCollaboration, saveExpert,
  type WorkspaceCollaboration, type WorkspaceExpert, type WorkspaceExpertDefinition, type WorkspaceSkill,
} from './api';
import { useWorkspaceCatalog } from './useWorkspaceCatalog';
import { WorkspaceExpertEditor } from './WorkspaceExpertEditor';
import { WorkspaceSkillDetail } from './WorkspaceSkillDetail';
import { WorkspaceSkillImportDialog } from './WorkspaceSkillImportDialog';

type SkillFilter = 'all' | 'enabled';
const FILTERS: { id: SkillFilter; title: string }[] = [
  { id: 'all', title: '全部' },
  { id: 'enabled', title: '已启用' },
];
const SKILL_SOURCES: Record<WorkspaceSkill['source'], string> = {
  octop: 'Octop', workspace: '平台内置', custom: '自定义',
};

export function WorkspaceCatalogPanel({ spaceId, section, active, revision }: {
  spaceId: string;
  section: 'experts' | 'skills';
  active: boolean;
  revision: number;
}) {
  const { catalog, setCatalog, loading, loadError, retry } = useWorkspaceCatalog(spaceId, revision);
  const [query, setQuery] = useState('');
  const [category, setCategory] = useState('');
  const [filter, setFilter] = useState<SkillFilter>('all');
  const [working, setWorking] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [editor, setEditor] = useState<WorkspaceExpert | 'new' | null>(null);
  const [detail, setDetail] = useState<WorkspaceSkill | null>(null);
  const [importOpen, setImportOpen] = useState(false);
  const mutation = useRef(false);
  const skillsView = section === 'skills';
  const title = skillsView ? '技能库' : '协作专家';
  const Icon = skillsView ? BookOpen : Bot;
  const disabled = active || loading || working || !!loadError;
  const editorExpert = editor && editor !== 'new' ? editor : undefined;
  const needle = query.trim().toLowerCase();
  const matches = (item: { id: string; title: string; description: string }) =>
    [item.id, item.title, item.description].some(value => value.toLowerCase().includes(needle));
  const categories = Array.from(new Set(catalog?.skills.map(skill => skill.category))).sort((a, b) => a.localeCompare(b, 'zh-CN'));
  const visibleExperts = catalog?.experts.filter(matches) ?? [];
  const visibleSkills = catalog?.skills.filter(skill => (
    matches(skill) && (!category || skill.category === category) &&
    (filter === 'all' || catalog.settings.skill_ids.includes(skill.id))
  )) ?? [];

  const commit = async (
    update: (current: WorkspaceCollaboration) => Promise<WorkspaceCollaboration>,
    message: string,
    onSaved?: () => void,
  ) => {
    if (!catalog || disabled || mutation.current) return;
    mutation.current = true;
    setWorking(true);
    setError('');
    setNotice('');
    try {
      setCatalog(await update(catalog));
      setNotice(message);
      onSaved?.();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      mutation.current = false;
      setWorking(false);
    }
  };

  const toggle = (key: 'expert_ids' | 'skill_ids', item: { id: string; title: string }, enabled: boolean) =>
    commit(current => {
      const selected = current.settings[key];
      const ids = enabled ? selected.filter(id => id !== item.id) : [...selected, item.id];
      return saveCollaboration(spaceId, { ...current.settings, [key]: ids });
    }, `${enabled ? '已停用' : '已启用'}「${item.title}」。`);

  const finishImport = (skill: WorkspaceSkill, enabled: boolean) => {
    setCatalog(current => current && ({
      ...current,
      skills: [...current.skills.filter(item => item.id !== skill.id), skill],
      settings: enabled ? { ...current.settings, skill_ids: [...new Set([...current.settings.skill_ids, skill.id])] } : current.settings,
    }));
    setQuery(skill.title);
    setCategory('');
    setFilter('all');
    setError('');
    setNotice(enabled ? '已导入并启用技能。' : '已导入技能，可在卡片上启用。');
    setImportOpen(false);
  };

  const deleteSkill = (skill: WorkspaceSkill) => commit(async () => {
    await removeSkill(spaceId, skill.id);
    // A previously imported skill can share an ID with a newly bundled skill.
    return readCollaboration(spaceId);
  }, `已移除「${skill.title}」。`);

  const persistExpert = (definition: WorkspaceExpertDefinition) => commit(async current => {
    const saved = await saveExpert(spaceId, definition, editorExpert?.id);
    setQuery(saved.title);
    return {
      ...current,
      experts: editorExpert ? current.experts.map(item => item.id === saved.id ? saved : item) : [...current.experts, saved],
    };
  }, editorExpert ? '专家已更新。' : '已创建专家，可在卡片上启用。', () => setEditor(null));

  const deleteExpert = (expert: WorkspaceExpert) => commit(async current => {
    await removeExpert(spaceId, expert.id);
    return {
      ...current,
      experts: current.experts.filter(item => item.id !== expert.id),
      settings: { ...current.settings, expert_ids: current.settings.expert_ids.filter(id => id !== expert.id) },
    };
  }, `已移除「${expert.title}」。`, () => setEditor(null));

  const selectExpert = (expert: WorkspaceExpert | 'new') => {
    setError('');
    setNotice('');
    setEditor(expert);
  };

  return (
    <section className="surface flex min-h-0 flex-1 flex-col overflow-hidden" aria-label={title}>
      <header className="shrink-0 space-y-3 border-b border-steel-100 px-4 py-3 sm:px-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex min-w-0 items-start gap-3">
            <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-brand-50 text-brand-600">
              <Icon size={18} aria-hidden="true" />
            </span>
            <div>
              <h3 className="text-sm font-semibold text-steel-900">{title}</h3>
              <p className="mt-0.5 text-xs leading-5 text-steel-600">
                {skillsView ? '浏览技能说明，为当前空间启用或导入可复用的工作流程。'
                  : '为当前空间启用参与分工的专家。账号下的专家也可以加入团队。'}
              </p>
            </div>
          </div>
          {skillsView ? <Button type="button" size="sm" variant="secondary" disabled={!catalog || disabled} onClick={() => setImportOpen(true)}>
            <Upload size={14} aria-hidden="true" /> 导入技能
          </Button> : <Button type="button" size="sm" variant="secondary" disabled={!catalog || disabled} onClick={() => selectExpert('new')}>
            <Plus size={14} aria-hidden="true" /> 添加专家
          </Button>}
        </div>
        <div className="flex flex-wrap items-center gap-2.5">
          <label className="flex h-8 min-w-[150px] flex-1 items-center gap-2 rounded-lg border border-steel-200 bg-white px-2.5 text-steel-500 focus-within:border-brand-500 sm:max-w-xs">
            <Search size={14} aria-hidden="true" />
            <input className="w-full min-w-0 bg-transparent text-xs text-steel-800 outline-none"
              aria-label={skillsView ? '搜索技能' : '搜索专家'} placeholder={skillsView ? '搜索名称或用途' : '搜索名称或专长'}
              value={query} onChange={event => setQuery(event.target.value)} />
          </label>
          {skillsView && <>
            <select aria-label="技能分类" value={category} onChange={event => setCategory(event.target.value)}
              className="h-8 rounded-lg border border-steel-200 bg-white px-2 text-xs text-steel-700">
              <option value="">全部分类</option>
              {categories.map(value => <option key={value} value={value}>{value}</option>)}
            </select>
            <div role="group" aria-label="技能状态" className="flex gap-0.5 rounded-lg bg-steel-100 p-0.5">
              {FILTERS.map(option => <button key={option.id} type="button" aria-pressed={filter === option.id}
                className="rounded-md px-2 py-1.5 text-xs text-steel-600 hover:text-brand-700 aria-pressed:bg-white aria-pressed:font-medium aria-pressed:text-brand-700"
                onClick={() => setFilter(option.id)}>{option.title}</button>)}
            </div>
          </>}
        </div>
        {active && <p className="text-xs text-steel-500">任务结束后可修改{skillsView ? '技能' : '专家'}。</p>}
        {!skillsView && catalog?.settings.mode === 'solo' && <p className="text-xs text-steel-500">当前为独立执行模式，专家会在切换到协作模式后参与任务。</p>}
        {(loadError || (!editor && error)) && <div role="alert" className="flex flex-wrap items-center gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
          <p>{loadError || error}</p>
          {loadError && <Button type="button" size="sm" variant="secondary" onClick={retry}>重试</Button>}
        </div>}
        {notice && <p role="status" className="text-xs text-brand-700">{notice}</p>}
      </header>
      <div className="min-h-0 flex-1 overflow-auto bg-steel-50/60 px-4 py-4 sm:px-5">
        {catalog ? (
          <>
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2 text-xs text-steel-500">
              <span>{skillsView ? visibleSkills.length : visibleExperts.length} 项</span>
              <span>当前空间已启用 {skillsView ? catalog.settings.skill_ids.length : catalog.settings.expert_ids.length} 项</span>
            </div>
            {(skillsView ? visibleSkills.length : visibleExperts.length) ? (
              <ul className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
                {skillsView ? visibleSkills.map(skill => {
                  const enabled = catalog.settings.skill_ids.includes(skill.id);
                  const isReference = skill.availability === 'reference';
                  return <ResourceCard key={skill.id} icon={BookOpen} title={skill.title} metadata={`${skill.category} · ${SKILL_SOURCES[skill.source]}`}
                    description={skill.description} enabled={enabled} reference={isReference}>
                    <Button type="button" size="sm" variant="ghost" aria-label={`查看技能 ${skill.title}`} onClick={() => setDetail(skill)}>
                      <Info size={14} aria-hidden="true" /> 详情
                    </Button>
                    <div className="ml-auto flex items-center gap-1">
                      {skill.custom && <IconButton type="button" title={`移除技能 ${skill.title}`} disabled={disabled}
                        onClick={() => void deleteSkill(skill)}><Trash2 size={14} aria-hidden="true" /></IconButton>}
                      {!isReference && <EnableButton title={skill.title} enabled={enabled} disabled={disabled}
                        onClick={() => void toggle('skill_ids', skill, enabled)} />}
                    </div>
                  </ResourceCard>;
                }) : visibleExperts.map(expert => {
                  const enabled = catalog.settings.expert_ids.includes(expert.id);
                  const source = expert.profile ? '我的专家' : expert.custom ? '空间自定义' : '平台内置';
                  return <ResourceCard key={expert.id} icon={Bot} title={expert.title} metadata={`${expert.executes ? '可执行' : '只读'} · ${source}`}
                    description={expert.description} enabled={enabled}>
                    {expert.custom && <Button type="button" size="sm" variant="ghost" aria-label={`编辑专家 ${expert.title}`}
                      disabled={disabled} onClick={() => selectExpert(expert)}><Pencil size={14} aria-hidden="true" /> 编辑</Button>}
                    <div className="ml-auto"><EnableButton title={expert.title} enabled={enabled} disabled={disabled}
                      onClick={() => void toggle('expert_ids', expert, enabled)} /></div>
                  </ResourceCard>;
                })}
              </ul>
            ) : <p className="rounded-xl border border-dashed border-steel-200 bg-white px-4 py-8 text-center text-xs text-steel-600">
              {skillsView ? '没有符合当前筛选的技能。' : '没有符合当前搜索的专家。'}
            </p>}
          </>
        ) : !loadError && <div className="grid min-h-32 place-items-center"><Spinner className="h-5 w-5" label={`加载${title}`} /></div>}
      </div>
      {editor && <WorkspaceExpertEditor expert={editorExpert} busy={working || active} error={error}
        onSave={values => void persistExpert(values)} onClose={() => { setError(''); setEditor(null); }}
        onRemove={editorExpert ? () => void deleteExpert(editorExpert) : undefined} />}
      {detail && <WorkspaceSkillDetail spaceId={spaceId} skill={detail} onClose={() => setDetail(null)} />}
      {importOpen && <WorkspaceSkillImportDialog spaceId={spaceId} onImported={finishImport} onClose={() => setImportOpen(false)} />}
    </section>
  );
}

function EnableButton({ title, enabled, disabled, onClick }: {
  title: string; enabled: boolean; disabled: boolean; onClick: () => void;
}) {
  const action = enabled ? '停用' : '启用';
  return <Button type="button" size="sm" variant={enabled ? 'secondary' : 'subtle'}
    aria-label={`${action} ${title}`} disabled={disabled} onClick={onClick}>{action}</Button>;
}

function ResourceCard({ icon: Icon, title, metadata, description, enabled, reference, children }: {
  icon: typeof Bot;
  title: string;
  metadata: string;
  description: string;
  enabled: boolean;
  reference?: boolean;
  children: ReactNode;
}) {
  return (
    <li className="flex min-w-0 flex-col rounded-xl border border-steel-200 bg-white transition-colors hover:border-brand-200">
      <div className="flex flex-1 flex-col gap-2 px-3.5 py-3.5">
        <div className="flex items-start gap-2.5">
          <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-brand-50 text-brand-600">
            <Icon size={17} aria-hidden="true" />
          </span>
          <div className="min-w-0 flex-1">
            <h4 className="break-words text-sm font-semibold text-steel-900">{title}</h4>
            <p className="mt-0.5 text-[11px] text-steel-500">{metadata}</p>
          </div>
          {(enabled || reference) && <span className={`inline-flex shrink-0 items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] ${reference ? 'bg-steel-100 text-steel-600' : 'bg-brand-50 text-brand-700'}`}>
            {enabled && <Check size={11} aria-hidden="true" />}{reference ? '仅参考' : '已启用'}
          </span>}
        </div>
        <p className="line-clamp-3 break-words text-xs leading-5 text-steel-600" title={description}>{description}</p>
      </div>
      <div className="flex min-h-12 items-center gap-1 border-t border-steel-100 px-2.5 py-1.5">{children}</div>
    </li>
  );
}
