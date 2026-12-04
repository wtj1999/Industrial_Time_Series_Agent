import { ClipboardCheck } from 'lucide-react';

export const QMS_AGENT = {
  id: 'qms-analysis',
  name: '锂电产线QMS分析智能体',
  category: 'QMS',
  icon: ClipboardCheck,
  description: '按基地、工艺路线和检验类型查询 QMS 检验标准及判定规则，并生成分析和核查建议。',
  suggestions: ['金寨三期制程检验标准上下限', '查询金寨二期来料检验项目及标准'],
} as const;
