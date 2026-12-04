import { Check, Circle, FolderOpen, Menu, MessageSquare, RefreshCw, RotateCcw } from 'lucide-react';
import { Link, useLocation } from 'react-router-dom';
import { useSession } from '@/context/SessionContext';
import { IconButton } from '@/components/ui/IconButton';
import { shortId, stageLabel, taskLabel } from '@/utils/format';
import { AnnouncementCenter } from '@/components/announcements/AnnouncementCenter';
import { AccountMenu } from '@/components/auth/AccountMenu';
import { PlatformBrand } from './PlatformBrand';
import './Header.css';

export function Header({ onOpenProfile, onOpenSidebar }: { onOpenProfile: () => void; onOpenSidebar: () => void }) {
  const { pathname } = useLocation();
  const { sessionInfo, sessionId, items, streaming, resetTask, refreshSessionInfo } = useSession();
  const turns = items.filter(item => item.kind === 'message').length;
  const isChat = pathname === '/chat' || pathname.startsWith('/chat/');

  if (!isChat) {
    return <div className="workspace-mobile-brand workspace-mobile-brand-standalone"><MobileBrandRow onOpenProfile={onOpenProfile} onOpenSidebar={onOpenSidebar} /></div>;
  }

  return (
    <header className="workspace-header">
      <div className="workspace-mobile-brand"><MobileBrandRow onOpenProfile={onOpenProfile} onOpenSidebar={onOpenSidebar} /></div>
      <div className="workspace-header-main">
        <div className="workspace-heading">
          <MessageSquare size={15} strokeWidth={1.6} aria-hidden="true" />
          <h1>对话工作台</h1>
          {sessionInfo?.current_task && (
            <span className="workspace-task">{taskLabel(sessionInfo.current_task)}</span>
          )}
          <span className="workspace-stage" role="status" aria-live="polite" data-running={streaming || undefined}>
            <span aria-hidden="true" />{sessionInfo ? stageLabel(sessionInfo.current_stage) : '等待开始'}
          </span>
        </div>
        <div className="workspace-actions">
          <IconButton title="刷新会话信息" onClick={() => void refreshSessionInfo()} disabled={streaming}>
            <RefreshCw className="h-4 w-4" />
          </IconButton>
          <IconButton title="重置当前任务" onClick={() => void resetTask()} disabled={streaming}>
            <RotateCcw className="h-4 w-4" />
          </IconButton>
        </div>
      </div>
      <div className="workspace-readiness" aria-label="任务准备状态">
        <span className="workspace-session" title={sessionId || '尚未创建会话'}>Session <code>{shortId(sessionId, 10, 6)}</code></span>
        <span className="workspace-turns">对话轮次 <b>{turns}</b></span>
        <span className="workspace-readiness-label">准备状态</span>
        <PreparationItem ready={!!sessionInfo?.has_csv_profile} complete="CSV 已画像" pending="等待数据画像" />
        <PreparationItem ready={!!sessionInfo?.has_confirmed_spec} complete="规格已确认" pending="等待规格确认" />
      </div>
    </header>
  );
}

function MobileBrandRow({ onOpenProfile, onOpenSidebar }: { onOpenProfile: () => void; onOpenSidebar: () => void }) {
  return (
    <div className="workspace-mobile-brand-row">
      <div className="flex min-w-0 items-center gap-1.5">
        <IconButton type="button" aria-label="打开侧边栏" title="打开侧边栏" aria-haspopup="dialog"
          aria-controls="mobile-app-sidebar" onClick={onOpenSidebar} className="shrink-0">
          <Menu size={18} aria-hidden="true" />
        </IconButton>
        <PlatformBrand />
      </div>
      <div className="workspace-actions">
        <Link to="/workspace" aria-label="我的空间" title="我的空间"
          className="grid h-9 w-9 shrink-0 place-items-center rounded-lg text-steel-600 hover:bg-steel-100 focus-visible:outline-brand-500">
          <FolderOpen size={17} />
        </Link>
        <AnnouncementCenter compact />
        <AccountMenu compact onOpenProfile={onOpenProfile} />
      </div>
    </div>
  );
}

function PreparationItem({ ready, complete, pending }: { ready: boolean; complete: string; pending: string }) {
  const Icon = ready ? Check : Circle;
  return <span className="workspace-preparation-item" data-ready={ready}>
    <Icon size={12} strokeWidth={1.8} aria-hidden="true" />{ready ? complete : pending}
  </span>;
}
