import { useId, useMemo, useRef, useState } from 'react';
import { BUBBLE_STYLE, BubbleLabels, bubbleLabelWidth, rangeLabel, usePlotWidth } from './NgDeepCharts';
import { targetComparisonSeries } from './targetPortraitData';
import type { IntervalBubble, PortraitRow } from './deepTypes';

const palette = ['#059669', '#2563eb', '#d97706', '#7c3aed', '#e11d48', '#0891b2', '#c2410c', '#4f46e5'];
const seriesColor = (index: number) => palette[index] ?? `hsl(${(index * 137.508) % 360} 65% 42%)`;
const percent = (value: number | null) => value === null ? '无样本' : new Intl.NumberFormat('zh-CN', { style: 'percent', maximumFractionDigits: 2 }).format(value);

export function NgTargetIntervalPlot({ rows, name, selectedIndex, onSelect, upstream = false }: {
  rows: PortraitRow[]; name: string; selectedIndex: number; onSelect: (index: number) => void; upstream?: boolean;
}) {
  const titleId = useId();
  const { ref, width } = usePlotWidth();
  const scroll = useRef<HTMLDivElement>(null);
  const [hovered, setHovered] = useState<number | null>(null);
  const [focused, setFocused] = useState<number | null>(null);
  const [selectedBin, setSelectedBin] = useState<number | null>(null);
  const comparison = useMemo(() => targetComparisonSeries(rows), [rows]);
  const series = comparison.series;
  const activeIndex = hovered ?? focused ?? selectedIndex;
  const active = series[activeIndex] ?? series[0];
  const bins = series[0]?.bubble.bins ?? [];
  const allBins = series.flatMap(item => item.bubble.bins);
  const labelWidth = Math.max(72, ...allBins.map(bin => bubbleLabelWidth(bin.NG, bin.OK, bin.ng_rate)));
  const plotWidth = Math.max(width, 94 + bins.length * labelWidth);
  const height = 452, left = 68, right = plotWidth - 26, top = 56, bottom = 262;
  const step = (right - left) / Math.max(1, bins.length);
  const x = (index: number) => left + step * (index + .5);
  const yMax = Math.min(1, Math.max(.01, ...allBins.map(bin => bin.ng_rate ?? 0)) * 1.16);
  const y = (value: number) => bottom - value / yMax * (bottom - top);
  const maxProducts = Math.max(1, ...allBins.map(bin => bin.product_count));
  const maxRadius = Math.min(BUBBLE_STYLE.maxRadius, step * .37);
  const radius = (count: number) => Math.sqrt(count / maxProducts) * maxRadius;
  const selected = active?.bubble.bins.find(bin => bin.index === selectedBin)
    ?? active?.bubble.bins.find(bin => bin.product_count > 0) ?? active?.bubble.bins[0];
  const stride = Math.max(1, Math.ceil(bins.length / Math.max(2, Math.floor((right - left) / 115))));
  const ticks = bins.filter((_, index) => index % stride === 0 && (index === bins.length - 1 || bins.length - 1 - index >= stride));
  if (bins.length && !ticks.includes(bins[bins.length - 1])) ticks.push(bins[bins.length - 1]);
  const describe = (row: PortraitRow, bin: IntervalBubble) => `${row.label} · ${rangeLabel(bin)}：NG占比 ${percent(bin.ng_rate)}，覆盖产品 ${bin.product_count}，NG ${bin.NG}，OK ${bin.OK}${upstream ? `，上游码 ${bin.upstream_code_count}，测量记录 ${bin.source_record_count}` : ''}`;
  const ordered = [...series.filter(item => item.index !== activeIndex), ...series.filter(item => item.index === activeIndex)];
  if (!comparison.compatible) return <p className="py-12 text-center text-xs text-steel-500">该历史结果的分组区间不一致，请重新分析后进行同图对比。</p>;
  return <div ref={ref} className="min-w-0 space-y-3" data-target-comparison="true">
    <div className="flex max-h-36 flex-wrap justify-end gap-x-4 gap-y-1 overflow-y-auto" role="group" aria-label="目标分布对比图例">
      {series.map(({ row, index }) => <button key={JSON.stringify(row.key)} type="button"
        aria-label={`突出显示目标分组：${row.label}`} aria-pressed={index === selectedIndex}
        data-series-legend={index} data-highlighted={index === activeIndex ? 'true' : 'false'}
        title={`${row.label}：NG ${row.NG} / ${row.NG + row.OK}`}
        className="inline-flex max-w-full items-center gap-1.5 rounded-sm px-0.5 py-1 text-[11px] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-steel-300 sm:max-w-64"
        onMouseEnter={() => setHovered(index)} onMouseLeave={() => setHovered(null)}
        onFocus={() => setFocused(index)} onBlur={() => setFocused(null)} onClick={() => onSelect(index)}>
        <span aria-hidden="true" className="h-2.5 w-2.5 shrink-0 rounded-full transition-opacity duration-150 motion-reduce:transition-none"
          style={{ background: seriesColor(index), opacity: index === selectedIndex ? 1 : .25 }} />
        <span className={`truncate ${index === selectedIndex ? 'font-medium text-steel-800' : 'text-steel-600'}`}>{row.label}</span>
      </button>)}
    </div>
    {!bins.length || !allBins.some(bin => bin.product_count) ? <p className="py-12 text-center text-xs text-steel-500">{upstream ? '没有有效参数，无法绘制区间气泡图。' : '没有有效目标值，无法绘制区间气泡图。'}</p> : <>
      <div ref={scroll} className="max-w-full overflow-x-auto" role="region" aria-label="目标区间对比图，可横向滚动" tabIndex={0}>
        <div style={{ width: plotWidth }}><svg data-chart={upstream ? 'bubble' : 'target-bubble'} data-highlight-series={activeIndex}
          viewBox={`0 0 ${plotWidth} ${height}`} width="100%" height={height} role="img" aria-labelledby={titleId}>
          <title id={titleId}>{`${name}各分组目标值区间与NG占比对比`}</title>
          <text x={8} y={18} fontSize={12} fill="#64748b">NG占比</text>
          {Array.from({ length: 5 }, (_, index) => {
            const value = yMax * index / 4, py = y(value);
            return <g key={index}><line x1={left} x2={right} y1={py} y2={py} stroke="#e2e8f0" /><text x={left - 9} y={py + 4} textAnchor="end" fontSize={12} fill="#64748b">{percent(value)}</text></g>;
          })}
          <line x1={left} x2={left} y1={top} y2={bottom} stroke="#cbd5e1" />
          {ticks.map(bin => <text key={bin.index} transform={`translate(${Math.max(52, Math.min(plotWidth - 52, x(bin.index)))},352) rotate(-35)`} textAnchor="middle" fontSize={11} fill="#64748b">{rangeLabel(bin)}</text>)}
          <text x={plotWidth / 2} y={436} textAnchor="middle" fontSize={12} fill="#64748b">{upstream ? '参数值区间' : '目标值区间'}</text>
          {ordered.map(({ row, index, bubble }) => <g key={JSON.stringify(row.key)} data-target-series={index}
            data-highlighted={index === activeIndex ? 'true' : 'false'}>
            {bubble.bins.filter(bin => bin.product_count > 0 && bin.ng_rate !== null).map(bin => <g key={bin.index}>
              <circle data-bin={bin.index} data-product-count={bin.product_count} data-ng-rate={bin.ng_rate}
                cx={x(bin.index)} cy={y(bin.ng_rate!)} r={radius(bin.product_count)}
                fill={seriesColor(index)} fillOpacity={index === activeIndex ? BUBBLE_STYLE.activeOpacity : .1}
                className="cursor-pointer transition-[fill-opacity] duration-150 motion-reduce:transition-none"
                role="button" tabIndex={index === activeIndex ? 0 : -1} aria-label={describe(row, bin)}
                onMouseEnter={() => setHovered(index)} onMouseLeave={() => setHovered(null)}
                onFocus={() => setFocused(index)} onBlur={() => setFocused(null)}
                onClick={() => { onSelect(index); setSelectedBin(bin.index); }}
                onKeyDown={event => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); onSelect(index); setSelectedBin(bin.index); } }}>
                <title>{describe(row, bin)}</title>
              </circle>
              <g opacity={index === activeIndex ? 1 : .16}>
                <BubbleLabels x={x(bin.index)} y={y(bin.ng_rate!)} radius={radius(bin.product_count)} NG={bin.NG} OK={bin.OK} share={bin.ng_rate} />
              </g>
            </g>)}
          </g>)}
        </svg></div>
      </div>
      <div className="flex flex-wrap items-center gap-2 text-xs text-steel-600">
        <label htmlFor={`${titleId}-bin`}>查看区间</label>
        <select id={`${titleId}-bin`} value={selected?.index ?? 0}
          className="max-w-full rounded-md border border-steel-200 bg-white px-2 py-1.5"
          onChange={event => { const index = Number(event.target.value); setSelectedBin(index); if (scroll.current) scroll.current.scrollLeft = x(index) - scroll.current.clientWidth / 2; }}>
          {active?.bubble.bins.map(bin => <option key={bin.index} value={bin.index}>{rangeLabel(bin)}{bin.product_count ? '' : ' · 无样本'}</option>)}
        </select>
      </div>
      {active && selected ? <p aria-live="polite" className="break-words rounded-lg bg-steel-50 px-3 py-2 text-xs leading-6 text-steel-700">{describe(active.row, selected)}</p> : null}
    </>}
  </div>;
}
