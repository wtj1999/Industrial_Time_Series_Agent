import type { DeepFeatureResult, PortraitRow, TargetPortrait } from './deepTypes';

export type TargetDimension = keyof TargetPortrait['dimensions'];
export interface TargetGroupColumn {
  key: string;
  label: string;
  members: Array<{ row: PortraitRow; index: number; shift: string | null }>;
}

// Keep a device's shifts together, including unknown shifts and identical device names on different lines.
export function targetGroupColumns(rows: PortraitRow[], dimension: TargetDimension, devices: PortraitRow[] = []): TargetGroupColumn[] {
  if (dimension !== 'device_shift') return rows.map((row, index) => ({
    key: JSON.stringify(row.key), label: row.label,
    members: [{ row, index, shift: dimension === 'shift' ? row.key[0] ?? row.label : null }],
  }));
  const deviceLabels = new Map(devices.map(row => [JSON.stringify(row.key), row.label]));
  const multipleLines = new Set(rows.map(row => JSON.stringify(row.key.slice(0, -2)))).size > 1;
  const columns = new Map<string, TargetGroupColumn>();
  rows.forEach((row, index) => {
    const identity = row.key.slice(0, -1), key = JSON.stringify(identity);
    if (!columns.has(key)) columns.set(key, { key,
      label: deviceLabels.get(key) ?? (multipleLines ? identity.join(' · ') : identity.at(-1)) ?? '未知设备', members: [] });
    columns.get(key)!.members.push({ row, index, shift: row.key.at(-1) ?? '未知班次' });
  });
  return [...columns.values()];
}

export function targetIntervalBubble(row: PortraitRow): NonNullable<DeepFeatureResult['bubble']> {
  if (row.bubble) return row.bubble;
  // Every valid target product has exactly one value. Preserve the recorded bin counts and edges.
  const bins = (row.histogram ?? []).map((bin, index) => {
    const count = bin.NG + bin.OK;
    return { ...bin, index, product_count: count, ng_rate: count ? bin.NG / count : null,
      source_record_count: count, upstream_code_count: 0, association_count: count };
  });
  return { strategy: 'equal_width', max_bins: bins.length, denominator: 'valid_target_products_within_interval',
    size_metric: 'product_count', range_min: bins[0]?.lower ?? null, range_max: bins.at(-1)?.upper ?? null,
    covered_products: bins.reduce((total, bin) => total + bin.product_count, 0), bins };
}

export function legacyFeaturePortrait(field: DeepFeatureResult, counts: {NG:number;OK:number}): TargetPortrait {
  const row: PortraitRow = {key:[], label:'总体', NG:counts.NG, OK:counts.OK, excluded:0,
    ng_share:counts.NG+counts.OK ? counts.NG/(counts.NG+counts.OK) : null, groups:field.groups,
    bubble:field.bubble, histogram:(field.bubble?.bins ?? []).map(({lower,upper,upper_inclusive,NG,OK})=>({lower,upper,upper_inclusive,NG,OK}))};
  return {dimensions:{overall:[row],device:[],shift:[],device_shift:[]},findings:[],unit:'target_material_association',
    grouping_basis:'target_process',rate_denominator:'current_NG_plus_confirmed_OK',rate_note:'',shift_note:''};
}

export function targetComparisonSeries(rows: PortraitRow[]) {
  const reference = rows.find(row => row.histogram?.length)?.histogram ?? [];
  let compatible = true;
  const series = rows.map((row, index) => {
    let histogram = row.histogram ?? [];
    if (!histogram.length && row.groups.NG.count + row.groups.OK.count === 0)
      histogram = reference.map(bin => ({ ...bin, NG: 0, OK: 0 }));
    if (histogram.length !== reference.length || histogram.some((bin, i) => {
      const other = reference[i];
      return !other || bin.lower !== other.lower || bin.upper !== other.upper || bin.upper_inclusive !== other.upper_inclusive;
    })) compatible = false;
    return { row, index, bubble: targetIntervalBubble({ ...row, histogram }) };
  });
  return { compatible, series };
}
