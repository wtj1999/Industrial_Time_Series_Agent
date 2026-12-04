import { useState, type FormEvent } from 'react';
import { CircleHelp } from 'lucide-react';
import { Button } from '@/components/ui/Button';
import { answerRun, errorMessage, type WorkspaceQuestionRequest } from './api';

interface DraftAnswer { options: string[]; text: string; custom: boolean }

export function WorkspaceQuestionCard({ spaceId, runId, request, uploading }: {
  spaceId: string;
  runId: string;
  request: WorkspaceQuestionRequest;
  uploading: boolean;
}) {
  const [draft, setDraft] = useState<DraftAnswer[]>(() => request.questions.map(question => ({
    options: [], text: '', custom: !question.options.length,
  })));
  const [status, setStatus] = useState<'ready' | 'sending' | 'sent'>('ready');
  const [error, setError] = useState('');
  const answers = draft.map(answer => answer.custom ? [answer.text.trim()].filter(Boolean) : answer.options);

  const update = (index: number, value: Partial<DraftAnswer>) => setDraft(current =>
    current.map((answer, position) => position === index ? { ...answer, ...value } : answer));

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (uploading || status !== 'ready' || answers.some(answer => !answer.length)) return;
    setStatus('sending');
    setError('');
    try {
      await answerRun(spaceId, runId, request.id, answers);
      setStatus('sent');
    } catch (err) {
      setError(errorMessage(err));
      setStatus('ready');
    }
  };

  return <form aria-label="向你提问" onSubmit={submit} className="space-y-3 rounded-xl border border-brand-200 bg-brand-50/40 px-3 py-3">
    <h3 className="flex items-center gap-2 text-sm font-semibold text-steel-900">
      <CircleHelp size={17} className="text-brand-600" aria-hidden="true" /> 向你提问
    </h3>
    {request.questions.map((question, index) => {
      const answer = draft[index];
      const field = `${request.id}-${index}`;
      return <fieldset key={field} disabled={status !== 'ready'} className="min-w-0 space-y-2">
        <legend className="mb-1 break-words text-sm font-medium text-steel-900">
          {question.header && <span className="mb-0.5 block text-xs text-steel-500">{question.header}</span>}
          {question.question}
        </legend>
        {question.options.length > 0 && <div className="grid gap-1.5">
          {question.options.map(option => <label key={option.label}
            className="flex cursor-pointer items-start gap-2 rounded-lg border border-steel-200 bg-white px-2.5 py-2 text-sm text-steel-800 has-[:checked]:border-brand-400">
            <input type={question.multi_select ? 'checkbox' : 'radio'} name={field} className="mt-1 accent-brand-600"
              checked={!answer.custom && answer.options.includes(option.label)} onChange={event => update(index, {
                custom: false,
                options: question.multi_select && !answer.custom
                  ? event.target.checked ? [...answer.options, option.label] : answer.options.filter(label => label !== option.label)
                  : [option.label],
              })} />
            <span className="min-w-0 break-words">
              {option.label}{option.description && <span className="mt-0.5 block text-xs text-steel-500">{option.description}</span>}
            </span>
          </label>)}
          <Button type="button" variant="ghost" size="sm" className="w-fit" onClick={() => update(index, { custom: !answer.custom })}>
            {answer.custom ? '使用预设选项' : '自定义回答'}
          </Button>
        </div>}
        {answer.custom && <textarea aria-label={question.question} value={answer.text} maxLength={1000} rows={2}
          placeholder="输入你的回答" onChange={event => update(index, { text: event.target.value })}
          className="w-full resize-y rounded-lg border border-steel-200 bg-white px-2.5 py-2 text-sm text-steel-800 focus:border-brand-500 focus:outline-none" />}
      </fieldset>;
    })}
    {error && <p role="alert" className="text-xs text-rose-700">{error}</p>}
    {status === 'sent' ? <p role="status" className="text-xs text-brand-700">答案已提交，任务正在继续。</p> :
      <div className="flex justify-end"><Button type="submit" size="sm" loading={status === 'sending'}
        disabled={uploading || answers.some(answer => !answer.length)}>提交回答</Button></div>}
  </form>;
}
