import React from 'react';
import { useAuraStore, auraStore } from '../../store/useAuraStore';
import {
  ShieldCheck,
  Sliders,
  Activity,
  Database,
  FileCheck,
  Users,
} from 'lucide-react';

export const AgentSidebar: React.FC = () => {
  const isLeftSidebarOpen = useAuraStore((s) => s.isLeftSidebarOpen);
  const activeTab = useAuraStore((s) => s.activeTab);
  const currentUser = useAuraStore((s) => s.currentUser);

  if (!isLeftSidebarOpen) return null;

  const isOfficer = currentUser?.role !== undefined && currentUser.role !== 'user';

  // Role-gated navigation items: Officers get full administrative tools; Students only get advisory auditing
  const navItems = isOfficer
    ? [
        ...[
        { id: 'AuditWorkbench' as const, label: 'Check a document', icon: 'shield' },
        { id: 'KnowledgeVault' as const, label: 'Policy Library', icon: 'database' },
        { id: 'Overview' as const, label: 'Overview', icon: 'activity' },
        ],
        ...(currentUser?.role === 'admin' ? [{ id: 'Members' as const, label: 'Members', icon: 'users' }] : []),
      ]
    : [
        { id: 'AuditWorkbench' as const, label: 'Check a document', icon: 'shield' },
      ];

  const renderNavIcon = (icon: string, isActive: boolean) => {
    switch (icon) {
      case 'shield':
        return <ShieldCheck className="w-[18px] h-[18px]" strokeWidth={1.7} />;
      case 'database':
        return <Database className="w-[18px] h-[18px]" strokeWidth={1.7} />;
      case 'activity':
        return <Activity className="w-[18px] h-[18px]" strokeWidth={1.7} />;
      case 'users':
        return <Users className="w-[18px] h-[18px]" strokeWidth={1.7} />;
      case 'pipeline':
        return <Sliders className="w-[18px] h-[18px]" strokeWidth={1.7} />;
      default:
        return <FileCheck className="w-[18px] h-[18px]" strokeWidth={1.7} />;
    }
  };

  return (
    <aside
      className="w-[248px] shrink-0 border-r select-none flex flex-col justify-between relative overflow-hidden"
      style={{
        background: 'var(--bg)',
        borderColor: 'var(--line)',
        minHeight: '760px',
      }}
    >
      {/* Top Workspace Navigation Links */}
      <div>
        <div className="flex items-center gap-3" style={{ padding: '24px 28px 22px' }}>
          <img src="/assets/aura/logo.svg" alt="" className="w-11 h-10 shrink-0" />
          <div>
            <b className="block text-[26px] font-light tracking-[0.3em] leading-none" style={{ color: 'var(--ink)' }}>AURA</b>
            <small className="block mt-1.5 text-[10.5px] tracking-wide" style={{ color: 'var(--mut)' }}>Audit · Verify · Trust</small>
          </div>
        </div>

        <nav className="flex flex-col">
          {navItems.map((item) => {
            const isActive = activeTab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => auraStore.setActiveTab(item.id)}
                className={`flex items-center gap-[14px] text-[14.5px] transition-all cursor-pointer font-medium ${
                  isActive ? 'on' : ''
                }`}
                style={{
                  padding: '11px 18px',
                  color: isActive ? 'var(--or)' : 'var(--ink)',
                  background: isActive ? '#d6ebe2' : 'transparent',
                  borderLeft: isActive ? '3px solid var(--or)' : '3px solid transparent',
                  margin: '2px 14px',
                  borderRadius: '10px',
                }}
              >
                <span className="w-9 h-9 rounded-full flex items-center justify-center shrink-0" style={{ background: 'var(--icon-bg)', color: 'var(--or)' }}>
                  {renderNavIcon(item.icon, isActive)}
                </span>
                <span>{item.label}</span>
              </button>
            );
          })}
        </nav>
      </div>

      {/* Mountain Landscape Artwork from assets/aura/mountains.png */}
      <img
        src="/assets/aura/mountains-side.jpg"
        alt="Mountain Landscape"
        className="mount aura-side-art select-none pointer-events-none"
        style={{
          position: 'absolute',
          left: 0,
          width: '100%',
          bottom: '0px',
          mixBlendMode: 'multiply',
          display: 'block',
          maskImage: 'linear-gradient(#0000, #000 22%)',
          WebkitMaskImage: 'linear-gradient(#0000, #000 22%)',
        }}
      />
    </aside>
  );
};
