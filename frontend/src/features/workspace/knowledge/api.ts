import { KNOWLEDGE, saveBlob, workspaceJson, workspaceRequest } from '../api';

export type KnowledgeScope = 'mine' | 'builtin' | 'market';
export type KnowledgeStatus = 'queued' | 'indexing' | 'ready' | 'failed';

export interface KnowledgeDefinition {
  title: string;
  description: string;
}

interface KnowledgeItem extends KnowledgeDefinition {
  id: string;
  author: string;
  updated_at: string;
  document_count: number;
}

export interface KnowledgeBase extends KnowledgeItem {
  ready_count: number;
  installed_from: string | null;
  publication_id: string | null;
}

export interface BuiltinKnowledge extends KnowledgeDefinition {
  id: string;
  collection: string;
}

export interface KnowledgePublication extends KnowledgeItem {
  installed_id: string | null;
}

export interface KnowledgeDocument {
  id: string;
  filename: string;
  size: number;
  status: KnowledgeStatus;
  chunk_count: number;
  error: string | null;
}

export type SelectableKnowledge = KnowledgeBase | BuiltinKnowledge;
type KnowledgeEntry = SelectableKnowledge | KnowledgePublication;
export type KnowledgeDetails = KnowledgeEntry & { documents: KnowledgeDocument[] };
export interface KnowledgePage { items: KnowledgeEntry[]; has_more: boolean }

export const KNOWLEDGE_PAGE_SIZE = 24;
export const MAX_EXPERT_KNOWLEDGE = 20;
export const ACCEPTED_KNOWLEDGE_FILES = '.txt,.md,.markdown,.csv,.tsv,.json,.jsonl,.yaml,.yml,.rst,.html,.htm,.pdf,.docx,.xlsx,.pptx';

const basePath = (id: string) => `${KNOWLEDGE}/${encodeURIComponent(id)}`;
const marketPath = (id: string) => `${KNOWLEDGE}/market/${encodeURIComponent(id)}`;
const documentPath = (id: string, docId: string) => `${basePath(id)}/documents/${encodeURIComponent(docId)}`;

export function listKnowledge(scope: KnowledgeScope, query: string, offset: number, signal?: AbortSignal) {
  const params = new URLSearchParams({ scope, q: query, offset: String(offset) });
  return workspaceJson<KnowledgePage>(`${KNOWLEDGE}?${params}`, { signal });
}

export function listSelectedKnowledge(ids: string[], signal?: AbortSignal) {
  const params = new URLSearchParams();
  ids.forEach(id => params.append('ids', id));
  return workspaceJson<SelectableKnowledge[]>(`${KNOWLEDGE}/selection?${params}`, { signal });
}

export const readKnowledge = (id: string, market: boolean, signal?: AbortSignal) =>
  workspaceJson<KnowledgeDetails>(market ? marketPath(id) : basePath(id), { signal });

export const saveKnowledge = (values: KnowledgeDefinition, id?: string) => workspaceJson<KnowledgeBase>(id ? basePath(id) : KNOWLEDGE, {
  method: id ? 'PUT' : 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(values),
});

export const deleteKnowledge = (id: string) => workspaceRequest(basePath(id), { method: 'DELETE' });

export const publishKnowledge = (id: string, publish: boolean) => workspaceJson<KnowledgeBase>(`${basePath(id)}/publication`, {
  method: publish ? 'PUT' : 'DELETE',
});

export const installKnowledge = (id: string) => workspaceJson<KnowledgeBase>(`${marketPath(id)}/install`, { method: 'POST' });

export const uploadKnowledgeDocument = (id: string, file: File) => workspaceJson<KnowledgeDocument>(
  `${basePath(id)}/documents?${new URLSearchParams({ filename: file.name })}`, {
    method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: file,
  },
);

export const retryKnowledgeDocument = (id: string, docId: string) =>
  workspaceJson<KnowledgeDocument>(`${documentPath(id, docId)}/retry`, { method: 'POST' });
export const deleteKnowledgeDocument = (id: string, docId: string) => workspaceRequest(documentPath(id, docId), { method: 'DELETE' });

export async function downloadKnowledgeDocument(id: string, doc: KnowledgeDocument) {
  const response = await workspaceRequest(`${documentPath(id, doc.id)}/download`);
  saveBlob(await response.blob(), doc.filename);
}
