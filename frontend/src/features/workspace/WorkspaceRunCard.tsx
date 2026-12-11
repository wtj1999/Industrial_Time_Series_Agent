import { memo } from 'react';
import { Bot, Check, ChevronDown, Circle, Loader2, Terminal, UsersRound, X } from 'lucide-react';
import { ChatResourceTags } from '@/components/chat/ChatResourcePicker';
import { Markdown } from '@/components/chat/Markdown';
import type { WorkspaceDelegation, WorkspaceRun, WorkspaceStep } from './api';
import { WorkspaceImage } from './WorkspaceImage';
import { WorkspaceQuestionCard } from './WorkspaceQuestionCard';

const labels: Record<string, string> = {
  ls: '列出文件', read_file: '读取文件', write_file: '写入文件', edit_file: '编辑文件',
  glob: '查找文件', grep: '搜索内容', delete: '删除文件', execute: '执行命令', task: '委派子任务',
  install_python_packages: '安装 Python 依赖', ask_user_question: '向你提问',
  web_fetch: '抓取网页', browser_use: '使用浏览器', search_knowledge: '检索知识库',
  cronjob_list: '列出定时任务', cronjob_get: '查看定时任务', cronjob_create: '创建定时任务',
  cronjob_update: '更新定时任务', cronjob_delete: '删除定时任务', cronjob_run_now: '立即执行定时任务',
};
const delegationStates: Record<WorkspaceDelegation['state'], string> = {
  queued: '排队中', running: '执行中', completed: '已完成', failed: '未完成', stopped: '已停止',
};

export const WorkspaceRunCard = memo(function WorkspaceRunCard({ run, spaceId, imagePaths, revision, expertTitle, uploading }: {
  run: WorkspaceRun;
  spaceId: string;
  imagePaths?: string[];
  revision: string;
  expertTitle?: string;
  uploading: boolean;
}) {
  const todos = run.progress.todos ?? [];
  const steps = run.progress.steps ?? [];
  const delegations = run.progress.delegations ?? [];
  const ownSteps = steps.filter(step => !step.delegation_id && !delegations.some(assignment => assignment.id === step.id));
  const running = run.status === 'running';
  const question = running ? run.progress.question : undefined;
  const userImages = run.attachments ?? [];

  return (
    <article className="space-y-3" aria-label="工作空间对话任务">
      <div className="flex justify-end">
        <div className="max-w-[88%] space-y-2 rounded-2xl rounded-tr-md bg-brand-50 px-4 py-3 text-sm leading-6 text-steel-900">
          {!!run.resources?.length && <ChatResourceTags items={run.resources} />}
          <p className="whitespace-pre-wrap break-words">{run.query}</p>
          {userImages.length > 0 && <div className="grid max-w-sm grid-cols-2 gap-2" aria-label="图片附件">
            {userImages.map(path => <WorkspaceImage key={path} id={spaceId} path={path} revision={revision} caption={false} />)}
          </div>}
        </div>
      </div>
      <div className="flex min-w-0 items-start gap-2.5">
        <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl border border-steel-200 bg-white text-brand-600" aria-hidden="true"><Bot size={17} /></span>
        <div className="min-w-0 flex-1 space-y-2 rounded-2xl rounded-tl-md border border-steel-100 bg-white px-3 py-3 sm:px-4">
          {expertTitle && <p className="break-words text-xs font-medium text-brand-700">{expertTitle}</p>}
          {running && !question && <p role="status" className="flex items-center gap-2 text-xs font-medium text-brand-700"><Loader2 size={14} className="animate-spin" /> 正在执行任务</p>}
          {run.status === 'stopped' && <p className="text-sm text-steel-600">任务已停止。</p>}
          {run.status === 'partial' && (
            <div role="status" className="text-sm text-amber-800">
              <p className="font-medium">部分完成</p>
              {run.error && <p>{run.error}</p>}
            </div>
          )}
          {run.status !== 'partial' && run.error && <p role="alert" className="text-sm text-rose-700">{run.error}</p>}
          {(todos.length > 0 || steps.length > 0 || delegations.length > 0) && (
            <details open={running || undefined} className="rounded-lg border border-steel-100 bg-steel-50/70">
              <summary className="flex cursor-pointer list-none items-center gap-2 px-2.5 py-2 text-xs font-medium text-steel-700">
                <Terminal size={14} className="text-steel-500" /> 执行记录 <ChevronDown size={14} className="ml-auto text-steel-400" />
              </summary>
              <div className="space-y-2 border-t border-steel-100 px-2.5 py-2">
                {todos.length > 0 && <ul className="space-y-1" aria-label="任务计划">
                  {todos.map((todo, index) => {
                    const Icon = todo.status === 'completed' ? Check : todo.status === 'in_progress' && running && !question ? Loader2 : Circle;
                    return <li key={`${index}-${todo.content}`} className="flex items-start gap-2 text-xs leading-5 text-steel-700">
                      <Icon size={13} className={`mt-1 shrink-0 ${Icon === Loader2 ? 'animate-spin text-brand-600' : 'text-steel-500'}`} aria-hidden="true" />
                      <span className="min-w-0 break-words">{todo.content}</span>
                    </li>;
                  })}
                </ul>}
                {delegations.length > 0 && <section className="space-y-1.5" aria-label={expertTitle ? '子智能体执行记录' : '专家协作'}>
                  <h3 className="flex items-center gap-1.5 text-xs font-medium text-steel-700">
                    <UsersRound size={14} className="text-brand-600" aria-hidden="true" /> {expertTitle ? '子智能体' : '专家协作'}
                  </h3>
                  {delegations.map(assignment => <ExpertProgress key={assignment.id} assignment={assignment}
                    steps={steps.filter(step => step.delegation_id === assignment.id)} running={running} />)}
                </section>}
                <StepList steps={ownSteps} running={running && !question} />
              </div>
            </details>
          )}
          {question && <WorkspaceQuestionCard key={question.id} spaceId={spaceId} runId={run.id} request={question} uploading={uploading} />}
          {run.answer && <div className="break-words"><Markdown content={run.answer} allowImages={false} /></div>}
          {imagePaths?.filter(path => !userImages.includes(path)).map(path => <WorkspaceImage key={path} id={spaceId} path={path} revision={revision} />)}
        </div>
      </div>
    </article>
  );
});

function ExpertProgress({ assignment, steps, running }: {
  assignment: WorkspaceDelegation;
  steps: WorkspaceStep[];
  running: boolean;
}) {
  const working = running && assignment.state === 'running';
  const Icon = working ? Loader2 : assignment.state === 'completed' ? Check : assignment.state === 'failed' ? X : Circle;
  return (
    <details open={working || undefined} className="rounded-lg border border-steel-100 bg-white text-xs">
      <summary className="flex cursor-pointer list-none items-center gap-2 px-2.5 py-2">
        <Icon size={13} aria-hidden="true"
          className={working ? 'animate-spin text-brand-600' : assignment.state === 'failed' ? 'text-rose-600' : 'text-steel-500'} />
        <span className="font-medium text-steel-800">{assignment.expert_title}</span>
        <span className="ml-auto text-steel-500">{delegationStates[assignment.state]}</span>
        <ChevronDown size={13} className="text-steel-400" aria-hidden="true" />
      </summary>
      <div className="space-y-2 border-t border-steel-100 px-2.5 py-2">
        <p className="whitespace-pre-wrap break-words text-steel-600">{assignment.description}</p>
        <StepList steps={steps} running={working} />
        {assignment.error && <p className="text-rose-700">{assignment.error}</p>}
        {assignment.result && <div aria-label="专家结果" className="rounded-md bg-steel-50 px-2.5 py-1.5 text-sm">
          <Markdown content={assignment.result} allowImages={false} />
        </div>}
      </div>
    </details>
  );
}

function StepList({ steps, running }: { steps: WorkspaceStep[]; running: boolean }) {
  if (!steps.length) return null;
  return (
    <ul className="space-y-1.5" aria-label="工具调用">
      {steps.map(step => {
        const Icon = step.state === 'completed' ? Check : step.state === 'failed' ? X : running ? Loader2 : Circle;
        return (
          <li key={step.id} className="rounded-lg border border-steel-100 bg-white p-2 text-xs text-steel-600">
            <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
              <Icon size={13} className={`shrink-0 ${Icon === Loader2 ? 'animate-spin text-brand-600' : step.state === 'failed' ? 'text-rose-600' : 'text-steel-500'}`} aria-hidden="true" />
              <span className="font-medium text-steel-800">{labels[step.tool] ?? step.tool}</span>
              {typeof step.exit_code === 'number' && <span className="text-steel-500">退出码 {step.exit_code}</span>}
            </div>
            {step.target && <pre className="mt-1.5 max-h-28 whitespace-pre-wrap break-all overflow-auto text-[11px] text-steel-700">{step.target}</pre>}
            {step.output && <pre className="mt-1.5 max-h-44 overflow-auto whitespace-pre-wrap break-all rounded-md bg-steel-900 p-2 text-[11px] text-steel-100">{step.output}</pre>}
          </li>
        );
      })}
    </ul>
  );
}
