import React from 'react';
import { useAuraStore, auraStore } from '../../store/useAuraStore';
import {
  ShieldCheck,
  Sliders,
  Activity,
  Database,
  FileCheck,
} from 'lucide-react';

export const AgentSidebar: React.FC = () => {
  const isLeftSidebarOpen = useAuraStore((s) => s.isLeftSidebarOpen);
  const activeTab = useAuraStore((s) => s.activeTab);
  const currentUser = useAuraStore((s) => s.currentUser);

  if (!isLeftSidebarOpen) return null;

  const isOfficer = currentUser?.role === 'officer';

  // Role-gated navigation items: Officers get full administrative tools; Students only get advisory auditing
  const navItems = isOfficer
    ? [
        { id: 'AuditWorkbench' as const, label: 'Check a document', icon: 'shield' },
        { id: 'KnowledgeVault' as const, label: 'Policy Library', icon: 'database' },
        { id: 'Overview' as const, label: 'Overview', icon: 'activity' },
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
        <h6
          className="font-medium text-[11px] tracking-[0.14em] uppercase"
          style={{
            color: 'var(--txt)',
            padding: '22px 30px 14px',
          }}
        >
          {isOfficer ? 'Reviewer' : 'Your workspace'}
        </h6>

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
                  padding: isActive ? '13px 36px 13px 23px' : '13px 36px',
                  color: isActive ? 'var(--or)' : 'var(--ink)',
                  background: isActive ? 'linear-gradient(90deg, #fbe3cf, #fbeee2)' : 'transparent',
                  borderLeft: isActive ? '3px solid var(--or)' : '3px solid transparent',
                  margin: isActive ? '0 12px 0 10px' : '0',
                  borderRadius: isActive ? '2px' : '0',
                }}
              >
                <span style={{ color: isActive ? 'var(--or)' : 'var(--ink)' }}>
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
        src="/assets/aura/mountains.png"
        alt="Mountain Landscape"
        className="mount select-none pointer-events-none"
        style={{
          position: 'absolute',
          left: 0,
          width: '100%',
          bottom: '176px',
          display: 'block',
          maskImage: 'linear-gradient(#0000, #000 22%)',
          WebkitMaskImage: 'linear-gradient(#0000, #000 22%)',
        }}
      />
    </aside>
  );
};
