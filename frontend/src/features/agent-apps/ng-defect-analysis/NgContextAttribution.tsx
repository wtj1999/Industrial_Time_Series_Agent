import { fmt } from './NgDeepCharts';
import type { ContextComparison, GroupCounts, RootFactor } from './deepTypes';
import { REPORT_RULES, type ContextEvidence } from './rootReportData';

const count = (group: GroupCounts) => group.NG + group.OK;
const percent = (value: number | null) => value === null ? '—' : `${(value * 100).toFixed(2)}%`;
const rate = (group: GroupCounts) => count(group) ? group.NG / count(group) : null;
const points = (value: number | null) => {
  if (value === null) return '—';
  const rounded = Number((100 * value).toFixed(2));
  return `${rounded > 0 ? '+' : ''}${rounded.toFixed(2)} 个百分点`;
};

function intervalLabel(cuts: number[], index: number) {
  if (!cuts.length) return '全部有效值';
  if (index === 0) return `≤ ${fmt(cuts[0])}`;
  if (index === cuts.length) return `> ${fmt(cuts[index - 1])}`;
  return `(${fmt(cuts[index - 1])}, ${fmt(cuts[index])}]`;
}

const controlLabels: Record<string, string> = {
  tenant_id: '租户', technics_line_name: '产线', device_name: '设备', shift: '班次', shift_date: '日期', produce_order_code: '工单',
};

const interpretations = {
  upstream: ['上游分布可能解释主要差距', '优先核对拉高NG差距的上游区间及其批次分配，再用同批物料跨组比较。'],
  partial: ['上游分布可能解释部分差距', '同时核对上游批次分配，以及同参数区间内仍偏高的组。'],
  residual: ['上游分布调整后仍有组内差异', '优先比较相同工单、物料与参数区间内的组间表现，再核查目标工序的测量与工艺记录。'],
  preliminary: ['调整后差距缩小，跨批次证据有限', '优先复核与偏高方向一致的区间，在更多日期和工单内重复比较。'],
  gap_not_reproduced: ['共同样本内未复现原始偏高', '核对日期、工单与物料分配，定位原始差距集中在哪些条件。'],
  insufficient: ['上游分布的解释证据不足', '优先补齐有效参数和共同覆盖，再核对组间差异。'],
} as const;

function coverage(comparison: ContextComparison, item: ContextEvidence) {
  return `偏高组 ${count(comparison.group)}/${item.row.NG + item.row.OK}（NG ${comparison.group.NG}/${item.row.NG}），对照 ${count(comparison.reference)}/${item.referenceNG + item.referenceOK}（NG ${comparison.reference.NG}/${item.referenceNG}）`;
}

export function NgContextAttribution({ item, factors, ranking, onValidate }: {
  item: ContextEvidence; factors: RootFactor[]; ranking: 'model' | 'distribution' | 'none'; onValidate: (id: string) => void;
}) {
  const evidence = item.upstream;
  if (!evidence) return null;
  const { context_only: context, joint, interpretation } = evidence;
  const check = item.adjustedCheck;
  const dimension = item.level === 'device' ? '设备' : '班次';
  const [conclusion, action] = check?.meetsThreshold ? [
    `上游分布调整后仍偏高，优先排查${dimension}`,
    item.level === 'device' ? '优先核查该设备的测量系统、工艺设定、报警及点检维护记录。'
      : '优先核查该班次的交接班、启停机、点检及工艺调整记录。',
  ] : interpretations[interpretation];
  const comparison = joint?.before;
  const adjusted = joint?.after;
  return <section className="min-w-0 space-y-3 rounded-lg bg-steel-50 p-3" aria-label="上游分布对照">
    <div>
      <h5 className="font-semibold text-steel-800">上游分布对照</h5>
      <p className="font-medium text-emerald-800" data-context-interpretation={check?.meetsThreshold ? 'located' : interpretation}>{conclusion}</p>
      <p className="text-steel-600">同{evidence.controls.map(key => controlLabels[key] ?? key).join('、')}比较。{context.before ? `仅对齐生产条件后的差距 ${points(context.before.gap)}。` : '共同生产条件样本不足。'}</p>
      {context.before ? <p className="text-steel-500">生产条件覆盖 {coverage(context, item)}</p> : null}
    </div>
    {joint ? <>
      <dl className="grid gap-2 sm:grid-cols-3" aria-label="联合比较">
        <div className="rounded-lg bg-white p-2"><dt className="text-steel-500">同一批可比样本 · 调整前</dt><dd className="font-semibold text-steel-800">{points(comparison?.gap ?? null)}</dd>
          {comparison ? <dd className="text-steel-500">{percent(comparison.group_rate)} / {percent(comparison.reference_rate)}</dd> : null}</div>
        <div className="rounded-lg bg-white p-2"><dt className="text-steel-500">上游分布对应差距</dt><dd className="font-semibold text-emerald-700">{points(joint.composition)}</dd></div>
        <div className="rounded-lg bg-white p-2"><dt className="text-steel-500">统一上游分布后 · 剩余差距</dt><dd className="font-semibold text-steel-800">{points(adjusted?.gap ?? null)}</dd>
          {adjusted ? <dd className="text-steel-500">{percent(adjusted.group_rate)} / {percent(adjusted.reference_rate)}</dd> : null}
          {check ? <dd className={check.meetsThreshold ? 'font-medium text-emerald-700' : 'text-steel-500'} aria-label="调整后偏高判定">
            {check.ratio === null ? check.meetsThreshold ? '对照组占比为零，偏高组仍偏高' : '两组占比均为零'
              : `为对照的 ${check.ratio.toFixed(2)} 倍 · ${check.meetsThreshold ? '达到' : '低于'}${REPORT_RULES.minRatio}倍阈值`}
          </dd> : null}</div>
      </dl>
      <p className="text-steel-600">共同覆盖 {coverage(joint, item)} · {joint.comparable_strata} 个可比条件
        {joint.batches.total && Math.abs(joint.composition ?? 0) >= .001 ? ` · ${joint.batches.consistent}/${joint.batches.total} 个日期×工单组合的分布影响方向一致` : ''}</p>
      {joint.reasons.length ? <p className="text-amber-700">{joint.reasons.join(' ')}</p> : null}
    </> : <p className="text-steel-600">当前没有可用于分布对照的上游候选。</p>}
    {evidence.factors.length ? <p className="text-steel-500">{ranking === 'model' ? '按模型预测贡献选取' : '按NG/OK分布差异选取'} {evidence.factors.length} 个候选。单因素估计可能重叠，联合比较同时统一这些因素的组合分布。</p> : null}
    {evidence.factors.map(entry => {
      const factor = factors.find(field => field.field_id === entry.field_id);
      if (!factor) return null;
      const groupSize = entry.intervals.reduce((total, bin) => total + count(bin.group), 0);
      const referenceSize = entry.intervals.reduce((total, bin) => total + count(bin.reference), 0);
      const { adjustment, worst_interval: riskInterval } = factor;
      return <details key={entry.field_id} className="min-w-0 rounded-lg border border-steel-200 bg-white p-2" data-context-factor={entry.field_id}>
        <summary className="cursor-pointer break-words text-steel-700">
          <strong>{factor.process_name} / {factor.name}</strong> · 每个产品的{entry.basis === 'spread' ? '极差' : '中位数'} · 分布对应差距 {points(entry.comparison.composition)}
          {entry.comparison.reasons.length ? ' · 共同证据有限' : ''}
        </summary>
        <div className="min-w-0 space-y-1 pt-2 text-steel-600">
          <p>共同覆盖 {coverage(entry.comparison, item)}</p>
          {entry.comparison.reasons.length ? <p className="text-amber-700">{entry.comparison.reasons.join(' ')}</p> : null}
          {entry.intervals.length ? <div className="max-w-full overflow-x-auto">
            <table className="w-full text-left" aria-label={`${factor.name}区间分布`}>
              <thead><tr className="border-b border-steel-200"><th className="px-2">参数区间</th><th className="px-2">偏高组分布 / NG占比</th><th className="px-2">对照分布 / NG占比</th><th className="px-2">共同区间贡献</th></tr></thead>
              <tbody>{entry.intervals.map(bin => <tr className="border-b border-steel-100" key={bin.index}>
                <td className="whitespace-nowrap px-2">{intervalLabel(entry.cuts, bin.index)}</td>
                <td className="px-2">{percent(groupSize ? count(bin.group) / groupSize : null)} / {percent(rate(bin.group))}<span className="block text-steel-500">NG {bin.group.NG} / {count(bin.group)}</span></td>
                <td className="px-2">{percent(referenceSize ? count(bin.reference) / referenceSize : null)} / {percent(rate(bin.reference))}<span className="block text-steel-500">NG {bin.reference.NG} / {count(bin.reference)}</span></td>
                <td className="px-2">{points(bin.contribution)}</td>
              </tr>)}</tbody>
            </table>
          </div> : null}
          <p>总体筛选 · Spearman {fmt(factor.target_relation.spearman)} · 位置/极差效应 {fmt(factor.distribution_effect)} / {fmt(factor.spread_effect)}
            {adjustment?.adjusted_risk_difference != null ? ` · 可比条件内占比差 ${points(adjustment.adjusted_risk_difference)}` : ''}
            {riskInterval ? ` · 高NG区间 [${fmt(riskInterval.lower)}, ${fmt(riskInterval.upper)}] · ${percent(riskInterval.ng_share)} · ${riskInterval.products} 个产品` : ''}</p>
          <button type="button" className="rounded-md border border-emerald-200 px-3 py-1 text-emerald-700 hover:bg-emerald-50" onClick={() => onValidate(entry.field_id)}>记录验证计划</button>
        </div>
      </details>;
    })}
    <p className="text-steel-700">{action}</p>
    <details className="text-steel-500"><summary className="cursor-pointer">分布对照口径</summary>
      <p>每个目标产品使用清洗后的上游参数中位数或极差，每个因素只落入一个区间。组间比较使用同一生产条件内、两侧各有至少3个产品的共同区间。调整后的NG占比按两侧平均区间分布估算。</p>
    </details>
  </section>;
}
