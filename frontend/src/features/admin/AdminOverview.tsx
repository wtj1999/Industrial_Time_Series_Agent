import { Activity, BookOpen, MailPlus, RefreshCw, Store, UserRoundPlus } from 'lucide-react';
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { Button } from '@/components/ui/Button';
import { Spinner } from '@/components/ui/Spinner';
import { adminError, type AccountOverview, type MailDraft, type WorkspaceOverview } from './api';
import { marketItemDraft, marketKindLabel, type MarketRow, type OverviewMailCategory, type OverviewMarket } from './mailContent';

const count = new Intl.NumberFormat('zh-CN');
const shortDay = (day: string) => `${day.slice(5, 7)}/${day.slice(8, 10)}`;

export interface OverviewSnapshot {
  accounts: PromiseSettledResult<AccountOverview>;
  workspace: PromiseSettledResult<WorkspaceOverview>;
}

export function AdminOverview({ days, result, market, onDays, onRefresh, onQuote }: {
  days: number;
  result?: OverviewSnapshot;
  market?: OverviewMarket;
  onDays: (days: number) => void;
  onRefresh: () => void;
  onQuote: (draft: MailDraft) => void;
}) {
  const accounts = result?.accounts.status === 'fulfilled' ? result.accounts.value : null;
  const workspace = result?.workspace.status === 'fulfilled' ? result.workspace.value : null;
  const accountDays = new Map(accounts?.trend.map(day => [day.date, day]));
  const workspaceDays = new Map(workspace?.trend.map(day => [day.date, day]));
  const trend = [...new Set([...accountDays.keys(), ...workspaceDays.keys()])].sort().map(date => ({
    date, users: accountDays.get(date)?.users, experts: workspaceDays.get(date)?.experts, skills: workspaceDays.get(date)?.skills,
  }));
  const newUsers = accounts?.trend.reduce((total, day) => total + day.users, 0);
  const cards = [
    { title: '平台注册用户', value: accounts?.totals.users, change: newUsers, detail: accounts && `已绑定邮箱 ${count.format(accounts.totals.users_with_email)} 人`, icon: UserRoundPlus, color: 'bg-brand-50 text-brand-700' },
    { title: '市场专家', value: workspace?.totals.experts, change: market?.newExperts, icon: Store, color: 'bg-violet-50 text-violet-700' },
    { title: '市场技能', value: workspace?.totals.skills, change: market?.newSkills, icon: BookOpen, color: 'bg-emerald-50 text-emerald-700' },
    { title: '空间活跃用户', value: workspace?.activity.active_users, detail: workspace && `${count.format(workspace.activity.runs)} 次任务执行`, icon: Activity, color: 'bg-sky-50 text-sky-700' },
  ];

  return (
    <section aria-label="运营概览" className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-base font-semibold text-steel-900">平台与市场</h2>
        <div className="flex flex-wrap items-center gap-2">
          <span className="mr-1 text-xs text-steel-500">北京时间 · 含今日</span>
          <div className="inline-flex gap-0.5 rounded-lg bg-steel-100 p-0.5" role="group" aria-label="统计周期">
            {[7, 30].map(period => <button type="button" key={period} aria-pressed={days === period} onClick={() => onDays(period)}
              className="rounded-md px-2.5 py-1.5 text-xs text-steel-600 hover:text-brand-700 focus-visible:outline-brand-500 aria-pressed:bg-white aria-pressed:font-medium aria-pressed:text-brand-700">近 {period} 天</button>)}
          </div>
          <Button type="button" size="sm" variant="secondary" disabled={!result} onClick={onRefresh}><RefreshCw size={14} aria-hidden="true" /> 刷新</Button>
        </div>
      </div>
      {!result ? <div className="surface grid min-h-60 place-items-center"><Spinner label="加载运营数据…" /></div> : <>
        {(result.accounts.status === 'rejected' || result.workspace.status === 'rejected') && <div role="alert" className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
          {result.accounts.status === 'rejected' && <p>账户数据 · {adminError(result.accounts.reason)}</p>}
          {result.workspace.status === 'rejected' && <p>空间与市场数据 · {adminError(result.workspace.reason)}</p>}
        </div>}
        <div className="grid grid-cols-2 gap-3 lg:gap-4 xl:grid-cols-4">
          {cards.map(({ title, value, change, detail, icon: Icon, color }) => <div key={title} className="surface min-w-0 p-3.5 sm:p-5">
            <div className="flex items-center gap-2.5">
              <span className={`grid h-8 w-8 shrink-0 place-items-center rounded-lg ${color}`}><Icon size={17} aria-hidden="true" /></span>
              <h3 className="text-sm font-medium text-steel-700">{title}</h3>
            </div>
            <p className="mt-3 text-2xl font-semibold tabular-nums text-steel-900 sm:text-3xl">{value == null ? '—' : count.format(value)}</p>
            <p className="mt-1.5 text-xs leading-5 text-steel-500">
              {change == null ? detail ?? '—' : `近 ${days} 天新增 ${count.format(change)}`}
              {change != null && detail && <span className="ml-2 whitespace-nowrap">{detail}</span>}
            </p>
          </div>)}
        </div>
        {trend.length > 0 && <section className="surface min-w-0 p-4 sm:p-5" aria-labelledby="admin-trend-title">
          <h3 id="admin-trend-title" className="text-base font-semibold text-steel-900">每日新增</h3>
          <div className="mt-3 h-60 sm:h-64">
            <ResponsiveContainer width="100%" height="100%" minWidth={0}>
              <BarChart data={trend} accessibilityLayer margin={{ left: -24, top: 8, right: 10 }} barGap={3}>
                <CartesianGrid vertical={false} stroke="#e4e8ef" />
                <XAxis dataKey="date" tickFormatter={shortDay} minTickGap={22} tickLine={false} tick={{ fontSize: 11, fill: '#4f5d78' }} />
                <YAxis allowDecimals={false} tickLine={false} axisLine={false} tick={{ fontSize: 11, fill: '#4f5d78' }} domain={[0, 'auto']} />
                <Tooltip labelFormatter={shortDay} cursor={{ fill: '#f3f5fa' }} contentStyle={{ borderRadius: 10, fontSize: 13 }} />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                {accounts && <Bar name="注册用户" dataKey="users" fill="#3366ff" radius={[4, 4, 0, 0]} maxBarSize={22} isAnimationActive={false} />}
                {workspace && <Bar name="上架专家" dataKey="experts" fill="#7c3aed" radius={[4, 4, 0, 0]} maxBarSize={22} isAnimationActive={false} />}
                {workspace && <Bar name="上架技能" dataKey="skills" fill="#059669" radius={[4, 4, 0, 0]} maxBarSize={22} isAnimationActive={false} />}
              </BarChart>
            </ResponsiveContainer>
          </div>
          {workspace && <p className="mt-2 text-xs text-steel-500">市场新增自本版本起记录上架时间。</p>}
        </section>}
        {workspace && market && <>
          <div className="grid min-w-0 gap-4 xl:grid-cols-2">
            <MarketList title="近期市场动态" empty={`近 ${days} 天暂无市场上架或更新。`} onQuote={onQuote}
              rows={market.recent} />
            <MarketList title="市场安装榜" caption="按当前保留的安装账号数排序" empty="暂无市场安装记录。" onQuote={onQuote} rows={market.popular} />
          </div>
          <MarketList title="市场新上架" category="release" onQuote={onQuote} rows={market.newListings}
            empty={workspace.new_listings ? `近 ${days} 天暂无新上架的专家或技能。` : '上架明细暂不可用，请刷新后重试。'}
            caption={market.newListings.length > 0 && market.newExperts + market.newSkills > market.newListings.length
              ? `近 ${days} 天上架 ${count.format(market.newExperts + market.newSkills)} 项 · 展示最新 ${market.newListings.length} 项` : undefined} />
        </>}
      </>}
    </section>
  );
}

function MarketList({ title, caption, empty, rows, category = 'digest', onQuote }: {
  title: string;
  caption?: string;
  empty: string;
  rows: MarketRow[];
  category?: OverviewMailCategory;
  onQuote: (draft: MailDraft) => void;
}) {
  return <section className="surface min-w-0 p-4 sm:p-5" aria-label={title}>
    <h3 className="text-base font-semibold text-steel-900">{title}</h3>
    {caption && <p className="mt-1 text-xs text-steel-500">{caption}</p>}
    {rows.length === 0 ? <p className="mt-4 text-sm text-steel-500">{empty}</p> : <ul className="mt-2 divide-y divide-steel-100">
      {rows.map(item => {
        const kind = marketKindLabel[item.kind];
        return <li key={`${item.kind}-${item.id}`} className="flex items-center gap-3 py-3">
          <span className="shrink-0 rounded-md bg-steel-100 px-2 py-1 text-xs font-medium text-steel-700">{kind}</span>
          <div className="min-w-0 flex-1">
            <p className="break-words text-sm font-medium text-steel-900">{item.title}</p>
            <p className="mt-0.5 break-words text-xs text-steel-500">{item.publisher} · {item.detail}</p>
            {item.description && <p className="mt-1 line-clamp-2 break-words text-xs leading-5 text-steel-600">{item.description}</p>}
          </div>
          <Button type="button" size="icon" variant="ghost" title="写入邮件" aria-label={`将${item.title}写入邮件`} onClick={() => onQuote(marketItemDraft(item, category))}>
            <MailPlus size={17} aria-hidden="true" />
          </Button>
        </li>;
      })}
    </ul>}
  </section>;
}
