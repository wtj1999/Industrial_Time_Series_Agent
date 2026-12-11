import { getAuthHeaders, handleUnauthorized } from '@/utils/user';
import type { ChatResource, ChatResourceRef } from '@/components/chat/ChatResourcePicker';

const BASE = '/api/workspace';
const SPACES = '/spaces';
const EXPERTS = '/experts';
const SKILLS = '/skills';
const AUTOMATIONS = '/automations';
export const KNOWLEDGE = '/knowledge';
export const MAX_QUERY_LENGTH = 6000;

export interface SpaceSummary {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface WorkspaceFile { path: string; size: number }
export interface WorkspaceTodo { content: string; status: 'pending' | 'in_progress' | 'completed' }
export interface WorkspaceStep {
  id: string;
  tool: string;
  target: string;
  state: 'running' | 'failed' | 'completed';
  delegation_id?: string;
  output?: string;
  exit_code?: number | null;
}
export interface WorkspaceDelegation {
  id: string;
  expert_id: string;
  expert_title: string;
  description: string;
  state: 'queued' | 'running' | 'completed' | 'failed' | 'stopped';
  result?: string;
  error?: string;
}
export interface WorkspaceQuestion {
  question: string;
  header?: string | null;
  options: { label: string; description: string }[];
  multi_select: boolean;
}
export interface WorkspaceQuestionRequest { id: string; questions: WorkspaceQuestion[] }
export interface WorkspaceRun {
  id: string;
  query: string;
  attachments?: string[];
  resources?: ChatResource[];
  answer: string;
  status: 'running' | 'completed' | 'partial' | 'failed' | 'stopped';
  error: string | null;
  progress: {
    todos?: WorkspaceTodo[];
    steps?: WorkspaceStep[];
    delegations?: WorkspaceDelegation[];
    question?: WorkspaceQuestionRequest;
  };
  created_at: string;
}
export interface WorkspaceDetail extends SpaceSummary {
  runs: WorkspaceRun[];
  files: WorkspaceFile[];
  expert?: WorkspaceExpertPersona & { archived: boolean; retired?: boolean };
  automation?: boolean;
}

export interface WorkspaceAutomationDefinition {
  name: string;
  trigger: string;
  timezone: string;
  task_type: 'text' | 'agent';
  prompt: string;
  enabled: boolean;
}
export interface WorkspaceAutomationExecution {
  id: string;
  scheduled_at: number | null;
  created_at: string;
  run_id: string | null;
  status: WorkspaceRun['status'] | 'queued' | 'waiting' | 'skipped' | 'canceled';
  error: string | null;
}
export interface WorkspaceAutomation extends WorkspaceAutomationDefinition {
  id: string;
  expert_id: string;
  expert_title: string;
  expert_archived: boolean;
  space_id: string;
  next_run_at: number | null;
  latest_execution: WorkspaceAutomationExecution | null;
  active_execution: WorkspaceAutomationExecution | null;
}
export interface WorkspacePreview { text: string | null; truncated: boolean }
export type WorkspaceMode = 'auto' | 'solo' | 'team';
export interface WorkspaceCollaborationSettings {
  mode: WorkspaceMode;
  expert_ids: string[];
  instructions: string;
}
export interface WorkspaceSkill {
  id: string;
  title: string;
  description: string;
  custom: boolean;
  category: string;
  source: 'octop' | 'workspace' | 'custom';
  availability: 'available' | 'reference';
  has_original: boolean;
}
export interface WorkspaceSkillDetail extends WorkspaceSkill {
  instructions: string;
  original_instructions: string | null;
  reference_reason: string;
  files: string[];
}
export interface WorkspaceAccountSkill extends WorkspaceSkill {
  package_id: string;
  publication_id: string | null;
  builtin_id: string | null;
  source_id: string | null;
  updated_at: string;
}
export interface WorkspaceSkillFile {
  path: string;
  content: string | null;
}
export interface WorkspaceSavedSkillFile {
  skill: WorkspaceAccountSkill;
  file: WorkspaceSkillFile;
}
export interface WorkspaceMarketSkill extends WorkspaceSkill {
  publication_id: string;
  publisher: string;
  installed: boolean;
}
export interface WorkspaceSkillLocation { scope: 'mine' | 'builtin' | 'market'; id: string }
export interface WorkspaceExpertDefinition {
  title: string;
  description: string;
  prompt: string;
  executes: boolean;
  welcome_message?: string;
}

interface WorkspaceExpertFile { id: string; title: string; content: string }
export interface WorkspaceExpertSkillFile extends WorkspaceExpertFile {
  reference_reason: string;
  custom?: boolean;
  files?: Record<string, string>;
  package_id?: string;
  file_paths?: string[];
}
export interface WorkspaceSubagentFile extends WorkspaceExpertFile { executes: boolean }
export interface WorkspaceSubagentSummary { id: string; title: string; description: string; category: string }
export interface WorkspaceExpertWorkspace {
  action_guide: string;
  skills: WorkspaceExpertSkillFile[] | null;
  subagents: WorkspaceSubagentFile[];
  knowledge_base_ids?: string[];
}
export interface WorkspaceExpertProfileDefinition extends WorkspaceExpertDefinition {
  workspace?: WorkspaceExpertWorkspace | null;
}
export interface WorkspaceExpertTool {
  name: string;
  label: string;
  category: string;
  configurable: boolean;
  enabled: boolean;
  reason: string;
}
export interface WorkspaceExpertSettings {
  workspace?: Partial<WorkspaceExpertWorkspace>;
  tools_disabled?: string[];
}
export type WorkspaceExpertInstall = Pick<WorkspaceExpertProfileDefinition, 'title' | 'executes' | 'prompt' | 'workspace'>;

export interface WorkspaceExpert extends Omit<WorkspaceExpertDefinition, 'prompt'> {
  id: string;
  custom: boolean;
  prompt?: string;
  profile?: boolean;
}
export interface WorkspaceExpertPersona extends Omit<WorkspaceExpertDefinition, 'prompt'> {
  id: string;
  welcome_message: string;
  quick_prompts: { title: string; prompt: string }[];
}
export type ExpertTemplateKind = 'builtin' | 'market';
export interface WorkspaceExpertProfile extends WorkspaceExpertPersona {
  prompt: string;
  template_kind: ExpertTemplateKind | null;
  template_id: string | null;
  publication_id: string | null;
  workspace?: WorkspaceExpertWorkspace | null;
  tools_disabled?: string[];
  tools?: WorkspaceExpertTool[];
}
export interface WorkspaceExpertTemplate {
  id: string;
  title: string;
  description: string;
  executes: boolean;
  source?: 'octop' | 'workspace';
  publisher?: string;
}
export interface WorkspaceExpertTemplateDetail extends WorkspaceExpertTemplate, WorkspaceExpertPersona {
  prompt: string;
  workspace?: WorkspaceExpertWorkspace | null;
}
export interface WorkspaceExpertMarket {
  items: WorkspaceExpertTemplate[];
  has_more: boolean;
}
export interface WorkspaceCollaboration {
  settings: WorkspaceCollaborationSettings;
  experts: WorkspaceExpert[];
}

async function request(path: string, options: RequestInit = {}) {
  const headers = new Headers(getAuthHeaders());
  new Headers(options.headers).forEach((value, key) => headers.set(key, value));
  const response = await fetch(`${BASE}${path}`, { ...options, headers, cache: 'no-store' });
  handleUnauthorized(response);
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const detail = body?.detail;
    if (typeof detail === 'string') throw new Error(detail);
    if ([EXPERTS, SKILLS, AUTOMATIONS, KNOWLEDGE].some(prefix => path.startsWith(prefix)) && Array.isArray(detail) && typeof detail[0]?.msg === 'string') {
      throw new Error(detail[0].msg.replace(/^Value error, /, ''));
    }
    throw new Error('工作空间请求失败，请稍后重试');
  }
  return response;
}

async function json<T>(path: string, options?: RequestInit): Promise<T> {
  return (await request(path, options)).json();
}

const spacePath = (id: string) => `${SPACES}/${encodeURIComponent(id)}`;
const runPath = (spaceId: string, runId: string) => `${spacePath(spaceId)}/runs/${encodeURIComponent(runId)}`;
const automationPath = (id: string) => `${AUTOMATIONS}/${encodeURIComponent(id)}`;
export const listAutomations = (signal?: AbortSignal) => json<WorkspaceAutomation[]>(AUTOMATIONS, { signal });
export const createAutomation = (definition: WorkspaceAutomationDefinition & { expert_id: string }) =>
  json<WorkspaceAutomation>(AUTOMATIONS, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(definition),
  });
export const updateAutomation = (id: string, patch: Partial<WorkspaceAutomationDefinition>) =>
  json<WorkspaceAutomation>(automationPath(id), {
    method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(patch),
  });
export const deleteAutomation = (id: string) => request(automationPath(id), { method: 'DELETE' });
export const runAutomationNow = (id: string) => request(`${automationPath(id)}/run-now`, { method: 'POST' });
export const listAutomationRuns = (id: string, offset: number, signal?: AbortSignal) =>
  json<{ items: WorkspaceAutomationExecution[]; has_more: boolean }>(`${automationPath(id)}/runs?offset=${offset}`, { signal });
export const workspaceUrl = (id: string) => `/workspace/${encodeURIComponent(id)}`;
export const listSpaces = (signal?: AbortSignal) => json<SpaceSummary[]>(SPACES, { signal });
export const createSpace = () => json<SpaceSummary>(SPACES, { method: 'POST' });
export const deleteSpace = (id: string) => request(spacePath(id), { method: 'DELETE' });
export const readSpace = (id: string, signal?: AbortSignal) => json<WorkspaceDetail>(spacePath(id), { signal });
export const listChatResources = (id: string, signal?: AbortSignal) => json<ChatResource[]>(`${spacePath(id)}/resources`, { signal });
export const readCollaboration = (id: string, signal?: AbortSignal) =>
  json<WorkspaceCollaboration>(`${spacePath(id)}/collaboration`, { signal });
export const saveCollaboration = (id: string, settings: WorkspaceCollaborationSettings) =>
  json<WorkspaceCollaboration>(`${spacePath(id)}/collaboration`, {
    method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(settings),
  });
const expertsPath = (id: string, expertId?: string) =>
  `${spacePath(id)}/experts${expertId ? `/${encodeURIComponent(expertId)}` : ''}`;
export const saveExpert = (id: string, definition: WorkspaceExpertDefinition, expertId?: string) =>
  json<WorkspaceExpert>(expertsPath(id, expertId), {
    method: expertId ? 'PUT' : 'POST',
    headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(definition),
  });
export const removeExpert = async (id: string, expertId: string) => {
  await request(expertsPath(id, expertId), { method: 'DELETE' });
};
const profilePath = (id: string) => `${EXPERTS}/${encodeURIComponent(id)}`;
const templatePath = (kind: ExpertTemplateKind, id: string) =>
  `${EXPERTS}/${kind === 'builtin' ? 'templates' : 'market'}/${encodeURIComponent(id)}`;
export const listExpertProfiles = (signal?: AbortSignal) => json<WorkspaceExpertProfile[]>(EXPERTS, { signal });
export const readExpertProfile = (id: string, signal?: AbortSignal) => json<WorkspaceExpertProfile>(profilePath(id), { signal });
export const listExpertSkills = (signal?: AbortSignal) => json<WorkspaceSkill[]>(`${EXPERTS}/skills`, { signal });
export const readExpertSkill = (id: string, signal?: AbortSignal) =>
  json<WorkspaceExpertSkillFile>(`${EXPERTS}/skills/${encodeURIComponent(id)}`, { signal });
export const listExpertSubagents = (signal?: AbortSignal) => json<WorkspaceSubagentSummary[]>(`${EXPERTS}/subagents`, { signal });
export const readExpertSubagent = (id: string, signal?: AbortSignal) =>
  json<WorkspaceSubagentFile>(`${EXPERTS}/subagents/${encodeURIComponent(id)}`, { signal });
export const listExpertTemplates = (signal?: AbortSignal) => json<WorkspaceExpertTemplate[]>(`${EXPERTS}/templates`, { signal });
export const listExpertMarket = (q: string, offset: number, signal?: AbortSignal) =>
  json<WorkspaceExpertMarket>(`${EXPERTS}/market?${new URLSearchParams({ q, offset: String(offset) })}`, { signal });
export const readExpertTemplate = (kind: ExpertTemplateKind, id: string, signal?: AbortSignal) =>
  json<WorkspaceExpertTemplateDetail>(templatePath(kind, id), { signal });
export const installExpertTemplate = (kind: ExpertTemplateKind, id: string, values?: WorkspaceExpertInstall) =>
  json<WorkspaceExpertProfile>(`${templatePath(kind, id)}/install`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(values ?? {}),
  });
export const saveExpertProfile = (definition: WorkspaceExpertProfileDefinition, expertId?: string) =>
  json<WorkspaceExpertProfile>(expertId ? profilePath(expertId) : EXPERTS, {
    method: expertId ? 'PUT' : 'POST',
    headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(definition),
  });
export const updateExpertSettings = (id: string, settings: WorkspaceExpertSettings) =>
  json<WorkspaceExpertProfile>(profilePath(id), {
    method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(settings),
  });
export const archiveExpertProfile = async (id: string) => {
  await request(profilePath(id), { method: 'DELETE' });
};
export const setExpertPublication = (id: string, published: boolean) =>
  json<WorkspaceExpertProfile>(`${profilePath(id)}/publication`, { method: published ? 'PUT' : 'DELETE' });
export const openExpertChat = (id: string, fresh = false) =>
  json<SpaceSummary>(`${profilePath(id)}/chat?fresh=${fresh}`, { method: 'POST' });
const accountSkillPath = (id: string) => `${SKILLS}/${encodeURIComponent(id)}`;
const accountSkillFilePath = (id: string, path: string, action = '') =>
  `${accountSkillPath(id)}/file${action}?${new URLSearchParams({ path })}`;
const skillPath = ({ scope, id }: WorkspaceSkillLocation) => scope === 'mine'
  ? accountSkillPath(id) : `${SKILLS}/${scope}/${encodeURIComponent(id)}`;
export const listAccountSkills = (signal?: AbortSignal) => json<WorkspaceAccountSkill[]>(SKILLS, { signal });
export const readAccountSkill = (id: string, signal?: AbortSignal) =>
  json<WorkspaceSkillDetail & { content: string }>(accountSkillPath(id), { signal });
export const listAccountSkillFiles = (id: string, signal?: AbortSignal) =>
  json<string[]>(`${accountSkillPath(id)}/files`, { signal });
export const readAccountSkillFile = (id: string, path: string, signal?: AbortSignal) =>
  json<WorkspaceSkillFile>(accountSkillFilePath(id, path), { signal });
export const saveAccountSkillFile = (id: string, path: string, content: string) =>
  json<WorkspaceSavedSkillFile>(accountSkillFilePath(id, path), {
    method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ content }),
  });
export const readSkill = (location: WorkspaceSkillLocation, signal?: AbortSignal) =>
  json<WorkspaceSkillDetail>(skillPath(location), { signal });
export const saveSkill = (content: string) => json<WorkspaceAccountSkill>(SKILLS, {
  method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ content }),
});
export const saveSkillPackage = (bundle: File | Record<string, string>) => {
  const zipped = bundle instanceof File;
  return json<WorkspaceAccountSkill>(`${SKILLS}/package`, {
    method: 'POST', headers: { 'Content-Type': zipped ? 'application/zip' : 'application/json' },
    body: zipped ? bundle : JSON.stringify(bundle),
  });
};
export const removeSkill = async (id: string) => {
  await request(accountSkillPath(id), { method: 'DELETE' });
};
export const publishSkill = (id: string, published: boolean) => json<WorkspaceAccountSkill>(`${accountSkillPath(id)}/publication`, {
  method: published ? 'PUT' : 'DELETE',
});
export const listMarketSkills = (query: string, offset: number, signal?: AbortSignal) =>
  json<{ items: WorkspaceMarketSkill[]; has_more: boolean }>(
    `${SKILLS}/market?${new URLSearchParams({ q: query, offset: String(offset) })}`, { signal },
  );
export const installBuiltinSkill = (id: string) =>
  json<WorkspaceAccountSkill>(`${skillPath({ scope: 'builtin', id })}/install`, { method: 'POST' });
export const installMarketSkill = (id: string) =>
  json<WorkspaceAccountSkill>(`${skillPath({ scope: 'market', id })}/install`, { method: 'POST' });
export const startRun = (id: string, query: string, attachments: string[] = [], resources: ChatResourceRef[] = []) => json<WorkspaceRun>(`${spacePath(id)}/runs`, {
  method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ query, attachments, resources }),
});
export const readRun = (id: string, runId: string, signal?: AbortSignal) => json<WorkspaceRun>(runPath(id, runId), { signal });
export const stopRun = (id: string, runId: string) => json<WorkspaceRun>(`${runPath(id, runId)}/stop`, { method: 'POST' });
export const answerRun = (id: string, runId: string, questionId: string, answers: string[][]) =>
  json<{ accepted: boolean }>(`${runPath(id, runId)}/answer`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ request_id: questionId, answers }),
  });
export const uploadFile = (id: string, file: File, attachment = false) => json<WorkspaceFile>(`${spacePath(id)}/files?${new URLSearchParams({ filename: file.name, attachment: String(attachment) })}`, {
  method: 'PUT', headers: { 'Content-Type': 'application/octet-stream' }, body: file,
});
export const previewFile = (id: string, path: string, signal?: AbortSignal) => json<WorkspacePreview>(
  `${spacePath(id)}/files/preview?${new URLSearchParams({ path })}`, { signal },
);

export async function readWorkspaceFile(id: string, path: string, signal?: AbortSignal) {
  const response = await request(`${spacePath(id)}/files/download?${new URLSearchParams({ path })}`, { signal });
  return response.blob();
}

export async function downloadFile(id: string, path: string) {
  saveBlob(await readWorkspaceFile(id, path), path.slice(path.lastIndexOf('/') + 1));
}

export async function downloadSkillPackage(location: WorkspaceSkillLocation, skillId: string) {
  const response = await request(`${skillPath(location)}/package`);
  saveBlob(await response.blob(), `${skillId}.zip`);
}

export async function downloadAccountSkillFile(id: string, path: string) {
  const response = await request(accountSkillFilePath(id, path, '/download'));
  saveBlob(await response.blob(), path.slice(path.lastIndexOf('/') + 1));
}

function saveBlob(blob: Blob, name: string) {
  const href = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = href;
  link.download = name;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(href), 1000);
}

export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : '工作空间请求失败，请稍后重试';
}

export { request as workspaceRequest, json as workspaceJson, saveBlob };
