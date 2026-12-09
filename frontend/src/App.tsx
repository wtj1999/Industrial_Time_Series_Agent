import { lazy, Suspense } from 'react';
import { Navigate, Route, Routes, useNavigate, useParams } from 'react-router-dom';
import { AppLayout } from '@/components/layout/AppLayout';
import { AuthPage } from '@/components/auth/AuthPage';
import { ChatRoute } from '@/components/chat/ChatRoute';
import { MyDataView } from '@/components/views/MyDataView';
import { MyModelsView } from '@/components/views/MyModelsView';
import { MyAgentsView } from '@/components/views/MyAgentsView';
import { BiConversationRoute } from '@/features/agent-apps/production-bi-analysis/BiConversationRoute';
import { WorkspacePage } from '@/features/workspace/WorkspacePage';
import { ADMIN_PATH, ADMIN_USERNAME } from '@/features/admin/api';
import { AuthProvider, useAuth } from '@/context/AuthContext';
import { SessionProvider } from '@/context/SessionContext';
import { Spinner } from '@/components/ui/Spinner';

const AdminPage = lazy(() => import('@/features/admin/AdminPage'));

export default function App() {
  return (
    <AuthProvider>
      <Root />
    </AuthProvider>
  );
}

/**
 * Render the right surface based on auth state.
 *
 *  - `initializing` → splash spinner (avoid flashing the AuthPage while
 *    we validate the stored session via GET /api/auth/me).
 *  - `user == null` → /login (AuthPage); any other path redirects there.
 *  - otherwise → SessionProvider + protected routes under AppLayout.
 *
 * URL structure (driven by react-router):
 *   /login             — auth page
 *   /                  — redirect → /chat
 *   /chat              — fresh / active chat (no specific session id)
 *   /chat/:sessionId   — open a past session
 *   /datasets          — data source categories
 *   /datasets/online   — online data sources
 *   /datasets/online/:sourceId — tables in one online source
 *   /datasets/offline  — uploaded files
 *   /models            — my models
 *   /agents            — my agents
 *   /workspace/:spaceId? — personal workspace with sandbox execution
 */
function Root() {
  const { user, initializing } = useAuth();

  if (initializing) {
    return (
      <div className="flex h-screen items-center justify-center bg-gradient-to-br from-steel-50 via-white to-brand-50/40">
        <Spinner label="正在验证会话…" />
      </div>
    );
  }

  if (!user) {
    return (
      <Routes>
        <Route path="/login" element={<AuthPage />} />
        <Route path="*" element={<Navigate to="/login" replace />} />
      </Routes>
    );
  }

  return (
    <SessionProvider>
      <Routes>
        {/* Logged-in users hitting /login bounce to the workspace. */}
        <Route path="/login" element={<Navigate to="/chat" replace />} />
        <Route path="/" element={<AppLayout />}>
          <Route index element={<Navigate to="/chat" replace />} />
          <Route path="chat" element={<ChatRoute />} />
          <Route path="chat/:sessionId" element={<ChatRoute />} />
          <Route path="datasets" element={<DataRoute kind="overview" />} />
          <Route path="datasets/online" element={<DataRoute kind="online" />} />
          <Route path="datasets/online/:sourceId" element={<DataRoute kind="online-tables" />} />
          <Route path="datasets/offline" element={<DataRoute kind="offline" />} />
          <Route path="datasets/offline/private" element={<DataRoute kind="offline-private" />} />
          <Route path="datasets/offline/public" element={<DataRoute kind="offline-public" />} />
          <Route path="models" element={<ModelsRoute />} />
          <Route path="agents" element={<AgentsRoute />} />
          <Route path="agents/bi/:agentId/:biSessionId?" element={<BiConversationRoute />} />
          <Route path="workspace/:spaceId?" element={<WorkspacePage />} />
          <Route path={ADMIN_PATH} element={user.username === ADMIN_USERNAME ? (
            <Suspense fallback={<div className="grid flex-1 place-items-center"><Spinner label="加载管理员空间…" /></div>}><AdminPage /></Suspense>
          ) : <Navigate to="/chat" replace />} />
        </Route>
        <Route path="*" element={<Navigate to="/chat" replace />} />
      </Routes>
    </SessionProvider>
  );
}

/** Thin wrapper that injects an `onBack` going back to /chat.
 *  Keeps MyDataView/MyModelsView free of any router coupling. */
function DataRoute({ kind }: { kind: 'overview' | 'online' | 'online-tables' | 'offline' | 'offline-private' | 'offline-public' }) {
  const navigate = useNavigate();
  const { sourceId } = useParams();
  return (
    <MyDataView
      key={kind}
      kind={kind}
      sourceId={sourceId}
      onBack={() => navigate(kind === 'overview' ? '/chat' : kind === 'online-tables' ? '/datasets/online' : kind === 'offline-private' || kind === 'offline-public' ? '/datasets/offline' : '/datasets')}
      onGoChat={() => navigate('/chat')}
      onOpen={(source) => navigate(`/datasets/${source}`)}
      onOpenOffline={(visibility) => navigate(`/datasets/offline/${visibility}`)}
      onOpenSource={(id) => navigate(`/datasets/online/${encodeURIComponent(id)}`)}
    />
  );
}

function ModelsRoute() {
  const navigate = useNavigate();
  return <MyModelsView onBack={() => navigate('/chat')} />;
}

function AgentsRoute() {
  const navigate = useNavigate();
  return <MyAgentsView onBack={() => navigate('/chat')} />;
}
