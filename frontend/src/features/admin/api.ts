import type { Announcement } from '@/components/announcements/feed';
import { API_BASE } from '@/services/api';
import { getAuthHeaders, handleUnauthorized } from '@/utils/user';

export const ADMIN_PATH = '/admin';
export const ADMIN_USERNAME = 'admin';
export const ADMIN_PAGE_SIZE = 12;
export const MAIL_BODY_LIMIT = 16000;

export interface AccountOverview {
  totals: { users: number; users_with_email: number };
  trend: { date: string; users: number }[];
}

interface MarketItem {
  id: string;
  kind: 'expert' | 'skill';
  title: string;
  publisher: string;
}

export interface WorkspaceOverview {
  totals: { experts: number; skills: number };
  activity: { active_users: number; runs: number };
  trend: { date: string; experts: number; skills: number }[];
  recent: (MarketItem & { updated_at: string; published_at: string | null })[];
  popular: (MarketItem & { installs: number })[];
  new_listings?: (MarketItem & { published_at: string; description: string })[];
}

export interface Recipient {
  user_id: string;
  username: string;
  email_hint: string | null;
}

export interface Audience {
  scope: 'all' | 'selected';
  user_ids: string[];
}

export type MailCategory = 'maintenance' | 'release' | 'digest' | 'other';
export interface MailDraft { category: MailCategory; subject: string; body: string }
export interface MailPreview { request_id: string; recipients: number; skipped: number }

export interface Campaign {
  id: string;
  subject: string;
  category: MailCategory;
  scope: Audience['scope'];
  created_at: number;
  pending: number;
  accepted: number;
  failed: number;
  uncertain: number;
  skipped: number;
  delivery_message: string | null;
}

interface Page<T> { items: T[]; has_more: boolean }
export type CampaignPage = Page<Campaign> & { smtp_issue: string | null };

export type AnnouncementDraft = Omit<Announcement, 'id' | 'published'> & { published: boolean };
export interface AdminAnnouncement extends AnnouncementDraft { id: string; revision: number }

async function request<T>(url: string, signal?: AbortSignal, body?: object, writeMethod: 'POST' | 'PUT' = 'POST'): Promise<T> {
  const response = await fetch(url, {
    signal,
    cache: 'no-store',
    method: body ? writeMethod : 'GET',
    headers: { ...getAuthHeaders(), ...(body ? { 'Content-Type': 'application/json' } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  });
  handleUnauthorized(response);
  if (!response.ok) {
    const error = await response.json().catch(() => null);
    const message = error?.detail ?? error?.error;
    throw new AdminRequestError(typeof message === 'string' ? message : '请求失败，请稍后重试', response.status);
  }
  return response.json() as Promise<T>;
}

export class AdminRequestError extends Error {
  constructor(message: string, public status: number) { super(message); }
}

export const adminError = (error: unknown) => error instanceof AdminRequestError ? error.message : '请求失败，请稍后重试';

const accountAdmin = `${API_BASE}/api/admin`;
export const readAccountOverview = (days: number, signal: AbortSignal) =>
  request<AccountOverview>(`${accountAdmin}/overview?days=${days}`, signal);
export const readWorkspaceOverview = (days: number, signal: AbortSignal) =>
  request<WorkspaceOverview>(`/api/workspace/admin/overview?days=${days}`, signal);
export const readRecipients = (q: string, offset: number, signal: AbortSignal) =>
  request<Page<Recipient>>(`${accountAdmin}/users?${new URLSearchParams({ q, offset: String(offset) })}`, signal);
export const readCampaigns = (offset: number, signal: AbortSignal) =>
  request<CampaignPage>(`${accountAdmin}/mail/campaigns?offset=${offset}`, signal);
export const previewMail = (audience: Audience) =>
  request<MailPreview>(`${accountAdmin}/mail/preview`, undefined, audience);
export const sendMail = (announcement: Audience & MailDraft & MailPreview) =>
  request<{ id: string }>(`${accountAdmin}/mail/campaigns`, undefined, announcement);
export const readAdminAnnouncements = (signal: AbortSignal) =>
  request<{ items: AdminAnnouncement[] }>(`${accountAdmin}/announcements`, signal);
export const savePlatformAnnouncement = (id: string, announcement: AnnouncementDraft & { revision: number }) =>
  request<AdminAnnouncement>(`${accountAdmin}/announcements/${encodeURIComponent(id)}`, undefined, announcement, 'PUT');
