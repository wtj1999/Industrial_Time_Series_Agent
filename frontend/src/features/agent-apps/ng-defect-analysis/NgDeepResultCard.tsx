import { useState } from 'react';
import { cn } from '@/utils/cn';
import type { DeepResult } from './deepTypes';
import { NgPortraitExplorer } from './NgPortraitExplorer';
import { NgFactorScreening, NgModelEvidence, NgRootReport, NgValidationRecords, type ValidationHandlers } from './NgRcaPanels';
import { NgMeasurementQuality, type QualityHandlers } from './NgMeasurementQuality';

const pill = (active: boolean) => cn(
  'inline-flex max-w-[240px] shrink-0 items-center rounded-md border px-2 py-0.5 text-[11px] font-medium transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500 focus-visible:ring-offset-2',
  active ? 'border-emerald-600 bg-emerald-600 text-white shadow-soft'
    : 'border-steel-200 bg-white text-steel-700 hover:border-emerald-300 hover:bg-emerald-50 hover:text-emerald-700',
);

export function NgDeepResultCard({ result: originalResult, onLoadValidations, onSaveValidation, onLoadQualityAudit }: { result: DeepResult } & ValidationHandlers & QualityHandlers) {
  const result = originalResult;
  const [step, setStep] = useState('portrait');
  const [validationField, setValidationField] = useState<string>();
  const [selectedFieldId, setSelectedFieldId] = useState<string | null>(null);
  return <section className="space-y-4 rounded-2xl border border-steel-200 bg-white p-4 shadow-soft sm:p-5">
    <div><h3 className="text-sm font-semibold text-steel-900">{result.ng_name} · 深度分析</h3><p className="mt-1 text-xs text-steel-500">{result.period.start_date} 至 {result.period.end_date} · 目标：{result.target.process_name} / {result.target.name}</p></div>
    <div className="flex flex-wrap gap-2 text-xs"><span className="rounded-lg bg-rose-50 px-3 py-2 text-rose-700">NG {result.counts.NG}</span><span className="rounded-lg bg-emerald-50 px-3 py-2 text-emerald-700">OK {result.counts.OK}</span></div>
    {result.measurement_quality ? <NgMeasurementQuality summary={result.measurement_quality} onLoadQualityAudit={onLoadQualityAudit} /> : null}
    {result.warnings.map(warning => <p key={warning} className="rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-800">{warning}</p>)}
    {result.root_cause ? <nav aria-label="根因分析流程" className="flex gap-1.5 overflow-x-auto pb-1">{[['portrait', '1 目标画像'], ['factors', '2 候选因素'], ['model', '3 多因素验证'], ['report', '4 证据报告'], ['validation', '5 现场验证']].map(([value, label]) => <button type="button" key={value} className={pill(step === value)} aria-pressed={step === value} onClick={() => setStep(value)}>{label}</button>)}</nav> : null}
    {step === 'portrait' ? <NgPortraitExplorer result={result} selectedFieldId={selectedFieldId} onSelectField={setSelectedFieldId} /> : null}
    {step === 'model' && result.root_cause ? <NgModelEvidence root={result.root_cause} /> : null}
    {step === 'report' && result.root_cause ? <NgRootReport root={result.root_cause} portrait={result.target_profile} processName={result.target.process_name} targetName={result.target.name} onValidate={id => { setValidationField(id); setStep('validation'); }} /> : null}
    {step === 'validation' && result.root_cause ? <NgValidationRecords root={result.root_cause} initialField={validationField} qualityView="automatic_cleaned" onLoadValidations={onLoadValidations} onSaveValidation={onSaveValidation} /> : null}
    {step === 'factors' && result.root_cause ? <NgFactorScreening factors={result.root_cause.factors} onSelect={id => {
      setSelectedFieldId(id); setStep('portrait');
    }} /> : null}
  </section>;
}
