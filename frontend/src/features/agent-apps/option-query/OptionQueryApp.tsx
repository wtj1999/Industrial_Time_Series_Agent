import { useEffect, useRef, useState } from 'react';
import { ChatInput } from '@/components/chat/ChatInput';
import { MessageBubble } from '@/components/chat/MessageBubble';
import { API_BASE } from '@/services/api';
import { notifyBiHistory } from '@/services/biSessions';
import type { Message } from '@/types';
import { genId } from '@/utils/format';
import { getAuthHeaders, handleUnauthorized } from '@/utils/user';
import { BiResultCard } from '../production-bi-analysis/BiResultCard';
import type { ProductionBiAgent } from '../production-bi-analysis/config';
import { OptionConfirmationCard } from './OptionConfirmationCard';
import { normalizeQueryOptions } from './selection';
import type { OptionConversation, OptionQueryTurn } from './types';

type QueryPayload = { query: string } | { confirm: { option_ids: string[] } };

interface Props {
  agent: ProductionBiAgent;
  endpoint: string;
  title: string;
  placeholder: string;
  footerText: string;
  busyText: string;
  initialConversation?: OptionConversation;
  includeAnalysisQuery?: boolean;
  columnsOnly?: boolean;
}

function message(role: Message['role'], content: string): OptionQueryTurn {
  return { id: genId(), kind: 'message', message: { role, content, timestamp: new Date().toISOString() } };
}

export function OptionQueryApp({
  agent, endpoint, title, placeholder, footerText, busyText,
  initialConversation, includeAnalysisQuery, columnsOnly,
}: Props) {
  const [sessionId] = useState(() => initialConversation?.thread_id ?? genId());
  const [turns, setTurns] = useState(() => initialConversation?.turns ?? []);
  const [loading, setLoading] = useState(false);
  const request = useRef<AbortController | null>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const initialQuestion = initialConversation?.turns.filter(
    (turn): turn is Extract<OptionQueryTurn, { kind: 'message' }> => turn.kind === 'message' && turn.message.role === 'user',
  ).at(-1)?.message.content;
  const analysisQuery = useRef(initialQuestion ?? '');
  const Icon = agent.icon;

  useEffect(() => () => request.current?.abort(), []);
  useEffect(() => {
    scroller.current?.scrollTo({ top: scroller.current.scrollHeight });
  }, [turns, loading]);

  async function run(payload: QueryPayload, confirmationTurnId?: string) {
    if (request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setLoading(true);
    try {
      const response = await fetch(`${API_BASE}${endpoint}`, {
        method: 'POST',
        signal: controller.signal,
        headers: { 'Content-Type': 'application/json', ...getAuthHeaders() },
        body: JSON.stringify({
          session_id: sessionId,
          ...(includeAnalysisQuery ? { analysis_query: analysisQuery.current } : {}),
          ...payload,
        }),
      });
      notifyBiHistory(response, sessionId);
      handleUnauthorized(response);
      const body = await response.json().catch(() => null);
      if (!response.ok) {
        const detail = typeof body?.detail === 'string' ? body.detail : body?.error;
        throw new Error(typeof detail === 'string' ? detail : `${agent.category} 查询失败`);
      }

      let next: OptionQueryTurn;
      if (body?.status === 'need_confirm' && body.content_type === 'options' && Array.isArray(body.confirm?.options)) {
        const options = normalizeQueryOptions(body.confirm.options, agent.category);
        next = {
          id: genId(),
          kind: 'confirm',
          response: { ...body, confirm: { ...body.confirm, options } },
          submitted: false,
          expired: false,
        };
      } else if (body?.status === 'success' && body.content_type === 'table') {
        next = { id: genId(), kind: 'result', response: body };
      } else if (body?.status === 'error' && body.content_type === 'text') {
        throw new Error(body.message || `${agent.category} 查询失败`);
      } else {
        throw new Error(`${agent.category} 服务响应格式不正确`);
      }
      if (!controller.signal.aborted) {
        setTurns(current => [
          ...current.map(turn => turn.kind === 'confirm' && turn.id === confirmationTurnId
            ? { ...turn, submitted: true }
            : turn),
          next,
        ]);
      }
    } catch (error) {
      if (!controller.signal.aborted) {
        const detail = error instanceof Error ? error.message : '请稍后重试';
        setTurns(current => [...current, message('assistant', `查询未完成：${detail}`)]);
      }
    } finally {
      if (request.current === controller) {
        request.current = null;
        setLoading(false);
      }
    }
  }

  function ask(query: string) {
    const question = query.trim();
    if (!question || request.current) return;
    analysisQuery.current = question;
    setTurns(current => [
      ...current.map(turn => turn.kind === 'confirm' && !turn.submitted ? { ...turn, expired: true } : turn),
      message('user', question),
    ]);
    void run({ query: question });
  }

  return (
    <div className="flex min-h-0 min-w-0 flex-1 flex-col bg-gradient-to-b from-steel-50/50 to-white">
      <div ref={scroller} className="flex-1 overflow-y-auto px-4 py-6 sm:px-6 lg:px-10">
        <div className="mx-auto w-full max-w-3xl">
          {turns.length === 0 && (
            <div className="mb-8 mt-8 flex flex-col items-center text-center">
              <span className="flex h-16 w-16 items-center justify-center rounded-2xl bg-gradient-to-br from-emerald-500 to-teal-700 text-white shadow-soft"><Icon size={32} /></span>
              <h2 className="mt-5 text-xl font-semibold text-steel-900">{title}</h2>
              <p className="mt-2 max-w-lg text-sm leading-6 text-steel-500">{agent.description}</p>
              <div className="mt-6 flex flex-wrap justify-center gap-2">
                {agent.suggestions.map(query => (
                  <button type="button" key={query} onClick={() => ask(query)} className="rounded-full border border-steel-200 bg-white px-3.5 py-1.5 text-xs text-steel-700 hover:border-emerald-300 hover:bg-emerald-50">{query}</button>
                ))}
              </div>
            </div>
          )}
          <div className="space-y-5">
            {turns.map(turn => {
              if (turn.kind === 'message') return <MessageBubble key={turn.id} message={turn.message} />;
              if (turn.kind === 'result') {
                return (
                  <BiResultCard
                    key={turn.id}
                    result={{ ...turn.response, data: turn.response.empty ? [] : turn.response.data }}
                    columnLabels={turn.response.columns}
                    columnsOnly={columnsOnly}
                    pageSize={turn.response.page_size ?? 10}
                    message={turn.response.message}
                    queryScope={turn.response.query_scope}
                    nullDisplay=""
                  />
                );
              }
              return (
                <OptionConfirmationCard
                  key={turn.id}
                  response={turn.response}
                  disabled={loading || turn.submitted || turn.expired}
                  submitted={turn.submitted}
                  expired={turn.expired}
                  onSubmit={option_ids => void run({ confirm: { option_ids } }, turn.id)}
                />
              );
            })}
          </div>
          {loading && <MessageBubble streaming message={{ role: 'assistant', content: '', timestamp: new Date().toISOString() }} />}
        </div>
      </div>
      <ChatInput
        streaming={loading}
        allowFileUpload={false}
        placeholder={placeholder}
        footerText={footerText}
        busyText={busyText}
        onSubmit={ask}
        onStop={() => {
          request.current?.abort();
          request.current = null;
          setLoading(false);
        }}
      />
    </div>
  );
}
