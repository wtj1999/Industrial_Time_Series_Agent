import type { Message } from '@/types';
import type { BiSuccessResponse } from '../production-bi-analysis/types';
import type { QueryOption } from './selection';

export interface OptionConfirmation {
  selection_mode: 'single' | 'multiple';
  options: QueryOption[];
  preselect?: string[];
  page_size?: number;
  shown_count?: number;
  total_count?: number;
}

export interface OptionPrompt {
  status: 'need_confirm';
  content_type: 'options';
  message?: string;
  confirm: OptionConfirmation;
}

export interface OptionResult extends BiSuccessResponse {
  content_type: 'table';
  message?: string;
  empty?: boolean;
  columns?: Record<string, string>;
  page_size?: number;
  query_scope?: string[];
}

export type OptionQueryTurn =
  | { id: string; kind: 'message'; message: Message }
  | { id: string; kind: 'confirm'; response: OptionPrompt; submitted: boolean; expired: boolean }
  | { id: string; kind: 'result'; response: OptionResult };

export interface OptionConversation {
  thread_id: string;
  turns: OptionQueryTurn[];
}
