import { OptionQueryApp } from '../option-query/OptionQueryApp';
import type { OptionConversation } from '../option-query/types';
import { CONTROL_PLAN_AGENT } from './config';

export function ControlPlanAnalysisApp({ initialConversation }: { initialConversation?: OptionConversation } = {}) {
  return (
    <OptionQueryApp
      agent={CONTROL_PLAN_AGENT}
      endpoint="/api/bi/control-plan/query"
      title="Control Plan 工艺参数查询"
      placeholder="输入基地、工序或工艺参数问题"
      footerText="Control Plan 工艺查询与分析 · 按提示确认路线和参数"
      busyText="Control Plan 查询与分析中"
      initialConversation={initialConversation}
      includeAnalysisQuery
    />
  );
}
