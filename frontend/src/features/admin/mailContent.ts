import type { MailDraft, WorkspaceOverview } from './api';

export type OverviewMailCategory = 'digest' | 'release';
export type OverviewMailDrafts = Partial<Record<OverviewMailCategory, MailDraft>>;

export interface MarketRow {
  id: string;
  kind: 'expert' | 'skill';
  title: string;
  publisher: string;
  detail: string;
  description?: string;
}

export const marketKindLabel = { expert: '专家', skill: '技能' } as const;
const subjects = { digest: '专家与技能市场动态', release: '专家与技能上新' } as const;
const marketEntry = '可在「我的空间」的专家市场或技能市场查看。';
const count = new Intl.NumberFormat('zh-CN');
const dateTime = new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' });
const displayTime = (value: string) => dateTime.format(new Date(value));

function describeRow(row: MarketRow): string {
  return [`${marketKindLabel[row.kind]}《${row.title}》 · ${row.publisher} · ${row.detail}`, row.description].filter(Boolean).join('\n');
}

function describeList(title: string, rows: MarketRow[]): string {
  return rows.length ? `${title}\n${rows.map(describeRow).join('\n\n')}` : '';
}

export function marketItemDraft(row: MarketRow, category: OverviewMailCategory): MailDraft {
  return { category, subject: subjects[category], body: describeRow(row) };
}

export function buildOverviewMarket(workspace: WorkspaceOverview, days: number) {
  const recent: MarketRow[] = workspace.recent.map(item => ({
    ...item, detail: `${item.published_at === item.updated_at ? '上架' : '更新'} · ${displayTime(item.updated_at)}`,
  }));
  const popular: MarketRow[] = workspace.popular.map(item => ({
    ...item, detail: `${count.format(item.installs)} 个账号安装`,
  }));
  const newListings: MarketRow[] = (workspace.new_listings ?? []).map(item => ({
    ...item, detail: `上架 · ${displayTime(item.published_at)}`,
  }));
  const newExperts = workspace.trend.reduce((total, day) => total + day.experts, 0);
  const newSkills = workspace.trend.reduce((total, day) => total + day.skills, 0);
  const firstDay = workspace.trend[0]?.date;
  const lastDay = workspace.trend[workspace.trend.length - 1]?.date;
  const period = firstDay && lastDay ? `${firstDay} 至 ${lastDay}（北京时间）` : `近 ${days} 天`;
  const summary = `${period}上架专家 ${count.format(newExperts)} 位、技能 ${count.format(newSkills)} 项。`;
  const drafts: OverviewMailDrafts = {};
  if (recent.length || popular.length) {
    drafts.digest = {
      category: 'digest', subject: subjects.digest,
      body: ['您好，以下是近期专家与技能市场动态。', summary, describeList('近期市场动态', recent),
        describeList('市场安装榜', popular), marketEntry].filter(Boolean).join('\n\n'),
    };
  }
  if (newListings.length) {
    const heading = newExperts + newSkills > newListings.length ? `最新上架 ${newListings.length} 项` : '新上架专家与技能';
    drafts.release = {
      category: 'release', subject: subjects.release,
      body: ['您好，专家与技能市场有新内容上线。', summary, describeList(heading, newListings), marketEntry].join('\n\n'),
    };
  }
  return { recent, popular, newListings, newExperts, newSkills, drafts };
}

export type OverviewMarket = ReturnType<typeof buildOverviewMarket>;
