import React from 'react';
import { useAppStore } from '../../store/appStore';

function Icon({ name, className }: { name: string; className: string }) {
  return (
    <span className={`material-symbols-outlined ${className}`} aria-hidden="true">
      {name}
    </span>
  );
}

/**
 * Workspace header — matches the shared header of the design's
 * Dependency Graph / File Inspector / PR Impact screens.
 */
export function TopNav() {
  const { currentRepo, activeView, setActiveView, searchQuery, setSearchQuery } = useAppStore();

  const navItems: Array<{ id: typeof activeView; label: string }> = [
    { id: 'overview', label: 'Overview' },
    { id: 'graph', label: 'Dependency Graph' },
    { id: 'inspector', label: 'File Inspector' },
    { id: 'impact', label: 'PR Impact' },
    { id: 'insights', label: 'Insights' },
    { id: 'report', label: 'Report' },
  ];

  const repoName = currentRepo ? `${currentRepo.name} · ${currentRepo.branch}` : 'patchpilot-demo · main';

  return (
    <header className="h-[60px] shrink-0 px-gutter-xl bg-dark-surface-container-low/90 backdrop-blur-md border-b border-dark-outline-variant/40 flex items-center justify-between gap-gutter-lg z-30">

      {/* Brand */}
      <button onClick={() => setActiveView('overview')} className="flex items-center gap-gutter-sm shrink-0">
        <div className="w-8 h-8 rounded-full bg-dark-surface-container border border-dark-outline-variant/50 flex items-center justify-center">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true">
            <circle cx="6" cy="6" r="2.5" stroke="#D2BBFF" strokeWidth="2" />
            <circle cx="18" cy="6" r="2.5" stroke="#4CD7F6" strokeWidth="2" />
            <circle cx="12" cy="18" r="2.5" stroke="#8B5CF6" strokeWidth="2" />
            <path d="M8.2 7.2L15.8 7.2M7.2 8.2L10.8 15.8M16.8 8.2L13.2 15.8"
              stroke="#958DA1" strokeWidth="1.6" strokeLinecap="round" />
          </svg>
        </div>
        <span className="font-headline text-title-md tracking-tight text-dark-on-surface font-semibold whitespace-nowrap">
          PATCHPILOT
        </span>
      </button>

      {/* Primary nav */}
      <nav aria-label="Primary navigation" className="flex items-center gap-gutter-xl">
        {navItems.map(({ id, label }) => (
          <button
            key={id}
            onClick={() => setActiveView(id)}
            className={`relative py-2 font-label text-label-md whitespace-nowrap ${
              activeView === id
                ? 'text-dark-on-surface'
                : 'text-dark-on-surface-variant hover:text-dark-on-surface transition-colors'
            }`}
          >
            <span>{label}</span>
            {activeView === id && (
              <span className="absolute left-0 right-0 bottom-0 h-0.5 rounded-full bg-dark-secondary" />
            )}
          </button>
        ))}
      </nav>

      {/* Right cluster */}
      <div className="flex items-center gap-gutter-sm shrink-0">
        <div className="flex items-center gap-1.5 px-gutter-md py-1 rounded-full bg-dark-surface-container/80 border border-dark-outline-variant/40">
          <span className="w-1.5 h-1.5 rounded-full bg-status-success" />
          <span className="font-mono text-mono-xs text-dark-on-surface whitespace-nowrap">{repoName}</span>
        </div>

        <div className="relative flex items-center w-44">
          <Icon name="search" className="text-[15px] text-dark-outline absolute left-3 pointer-events-none" />
          <input
            id="globalSearchInput"
            type="search"
            placeholder="Search..."
            value={searchQuery}
            onChange={e => setSearchQuery(e.target.value)}
            className="w-full pl-8 pr-3 py-1 rounded-full bg-dark-surface-container-lowest border border-dark-outline-variant/50 text-dark-on-surface font-body text-body-sm placeholder:text-dark-outline focus:border-dark-secondary focus:outline-none"
          />
        </div>

        <button
          onClick={() => setActiveView('impact')}
          className="inline-flex items-center gap-1.5 px-gutter-md py-1.5 rounded-full bg-dark-secondary text-dark-on-secondary hover:opacity-90 font-label text-label-sm font-semibold whitespace-nowrap"
        >
          <span>PR #142</span>
          <Icon name="arrow_forward" className="text-[15px]" />
        </button>
      </div>
    </header>
  );
}
