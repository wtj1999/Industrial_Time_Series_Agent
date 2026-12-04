import { useMemo, useRef } from 'react';
import { NgTargetPortrait } from './NgTargetPortrait';
import { legacyFeaturePortrait } from './targetPortraitData';
import type { DeepFeatureResult, DeepResult } from './deepTypes';

const pill = (active: boolean) => `inline-flex max-w-[240px] shrink-0 items-center rounded-md border px-2.5 py-1 text-xs ${active ? 'border-emerald-600 bg-emerald-600 text-white' : 'border-steel-200 bg-white text-steel-600 hover:border-emerald-300'}`;

export function NgPortraitExplorer({ result, selectedFieldId, onSelectField }: {
  result: DeepResult; selectedFieldId: string | null; onSelectField: (id: string | null) => void;
}) {
  const lastUpstream = useRef(selectedFieldId);
  const processes = useMemo(() => {
    const groups = new Map<string, {key:string;name:string;fields:DeepFeatureResult[]}>();
    for (const field of result.boxes) {
      const code = field.process_code ?? /^(C\d+)\./.exec(field.field_id)?.[1];
      const key = code ? `code:${code}` : `name:${field.process_name}`;
      const group = groups.get(key) ?? {key,name:field.process_name,fields:[]};
      group.fields.push(field);groups.set(key,group);
    }
    return [...groups.values()];
  }, [result.boxes]);
  const target = selectedFieldId === null && !!result.target_profile;
  const selectedProcess = processes.find(process => process.fields.some(field => field.field_id === selectedFieldId)) ?? processes[0];
  const field = selectedProcess?.fields.find(item => item.field_id === selectedFieldId) ?? selectedProcess?.fields[0];
  const choose = (id: string) => {lastUpstream.current=id;onSelectField(id)};
  return <div className="min-w-0 space-y-3" aria-label="画像字段选择">
    <div role="group" aria-label="画像字段来源" className="flex flex-wrap gap-1.5">
      <button type="button" aria-label="查看目标字段" aria-pressed={target} disabled={!result.target_profile}
        className={pill(target)} onClick={()=>onSelectField(null)}>目标字段 · {result.target.name}</button>
      <button type="button" aria-label="查看上游字段" aria-pressed={!target} disabled={!result.boxes.length}
        className={pill(!target)} onClick={()=>choose(lastUpstream.current ?? result.boxes[0].field_id)}>上游字段</button>
    </div>
    {!target && selectedProcess && field ? <>
      <div role="group" aria-label="分析工序" className="flex gap-1.5 overflow-x-auto pb-1">
        {processes.map(process=><button key={process.key} type="button" title={process.name}
          aria-label={`查看工序：${process.name}`} aria-pressed={selectedProcess.key===process.key}
          className={pill(selectedProcess.key===process.key)} onClick={()=>choose(process.fields[0].field_id)}><span className="truncate">{process.name}</span></button>)}
      </div>
      <div role="group" aria-label={`${selectedProcess.name}特征字段`} className="flex flex-wrap gap-1.5">
        {selectedProcess.fields.map(item=><button key={item.field_id} type="button" title={item.name}
          aria-label={`查看字段：${item.name}`} aria-pressed={item.field_id===field.field_id}
          className={pill(item.field_id===field.field_id)} onClick={()=>choose(item.field_id)}><span className="truncate">{item.name}</span></button>)}
      </div>
      <NgTargetPortrait key={field.field_id} portrait={field.profile ?? legacyFeaturePortrait(field,result.counts)}
        name={field.name} feature={field} targetProcessName={result.target.process_name} />
    </> : target && result.target_profile ? <NgTargetPortrait key="target" portrait={result.target_profile} name={result.target.name} />
      : <p className="py-6 text-center text-xs text-steel-500">暂无可展示的字段分布。</p>}
  </div>;
}
