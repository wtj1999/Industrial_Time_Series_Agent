import { OptionQueryApp } from '../option-query/OptionQueryApp';
import type { OptionConversation } from '../option-query/types';
import { QMS_AGENT } from './config';

export function QmsAnalysisApp({ initialConversation }: { initialConversation?: OptionConversation }) {
  return (
    <OptionQueryApp
      agent={QMS_AGENT}
      endpoint="/api/bi/qms/query"
      title="QMS 检验标准查询"
      placeholder="输入基地、检验类型或检验项目"
      footerText="按提示确认检验类型和查询范围"
      busyText="QMS 查询与分析中"
      initialConversation={initialConversation}
      columnsOnly
    />
  );
}
