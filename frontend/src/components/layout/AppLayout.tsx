import { useEffect, useRef, useState } from 'react';
import { Outlet, useLocation, useNavigate } from 'react-router-dom';
import { Header } from './Header';
import { Sidebar } from './Sidebar';
import { useSession } from '@/context/SessionContext';
import { AccountProfile } from '@/components/auth/AccountProfile';
import { AccountSecurityNotice, BindEmailDialog } from '@/components/auth/AccountSecurityNotice';
import { AnnouncementProvider } from '@/components/announcements/AnnouncementCenter';
import { useWorkspaceHistory, type WorkspaceHistory } from '@/features/workspace/useWorkspaceHistory';

export interface AppOutletContext {
  pendingExample: string;
  onConsumeInjected: () => void;
  sendQuery: (query: string, file?: File | null) => Promise<void>;
  streaming: boolean;
  stop: () => void;
  workspaceHistory: WorkspaceHistory;
}

export function AppLayout() {
  const navigate = useNavigate();
  const { key: locationKey } = useLocation();
  const { sendQuery, streaming, stop } = useSession();
  const workspaceHistory = useWorkspaceHistory();
  const [pendingExample, setPendingExample] = useState<string>('');
  const [profileOpen, setProfileOpen] = useState(false);
  const [bindEmailOpen, setBindEmailOpen] = useState(false);
  const [desktop, setDesktop] = useState(() => window.matchMedia('(min-width: 1024px)').matches);
  const mobileSidebar = useRef<HTMLDialogElement>(null);
  const openProfile = () => setProfileOpen(true);
  const openBindEmail = () => setBindEmailOpen(true);
  const closeSidebar = () => mobileSidebar.current?.close();

  useEffect(() => {
    const desktopViewport = window.matchMedia('(min-width: 1024px)');
    const syncViewport = () => {
      if (desktopViewport.matches) mobileSidebar.current?.close();
      setDesktop(desktopViewport.matches);
    };
    syncViewport();
    desktopViewport.addEventListener('change', syncViewport);
    return () => desktopViewport.removeEventListener('change', syncViewport);
  }, []);

  useEffect(() => {
    mobileSidebar.current?.close();
  }, [locationKey]);

  const sidebar = <Sidebar
    workspaceHistory={workspaceHistory}
    onClose={desktop ? undefined : closeSidebar}
    onOpenProfile={() => { closeSidebar(); openProfile(); }}
    onPickExample={prompt => {
      setPendingExample(prompt);
      navigate('/chat');
    }}
  />;

  return (
    <AnnouncementProvider><div className="flex h-full min-h-0">
      {desktop ? sidebar : (
        <dialog id="mobile-app-sidebar" ref={mobileSidebar} className="sidebar-drawer" aria-label="侧边导航"
          onClick={event => { if (event.target === event.currentTarget) closeSidebar(); }}>
          {sidebar}
        </dialog>
      )}
      <div className="flex min-h-0 min-w-0 flex-1 flex-col">
        <Header onOpenProfile={openProfile} onOpenSidebar={() => mobileSidebar.current?.showModal()} />
        <AccountSecurityNotice onBindEmail={openBindEmail} />
        <main className="relative flex min-h-0 min-w-0 flex-1 flex-col">
          <Outlet
            context={
              {
                pendingExample,
                onConsumeInjected: () => setPendingExample(''),
                sendQuery,
                streaming,
                stop,
                workspaceHistory,
              } satisfies AppOutletContext
            }
          />
        </main>
      </div>
      {profileOpen && <AccountProfile onClose={() => setProfileOpen(false)} onBindEmail={openBindEmail} />}
      {bindEmailOpen && <BindEmailDialog onClose={() => setBindEmailOpen(false)} />}
    </div></AnnouncementProvider>
  );
}
