import React, { useCallback, useRef, useState } from 'react';
import { useAppStore } from '../store/appStore';
import { api } from '../services/api';
import { LoadingSpinner } from '../components/ui/LoadingSpinner';

/* ─────────────────────────────────────────────────────────────────
   Hero art. The design referenced a remote image that is no longer
   served (it redirects to a Google sign-in page), so the same artwork
   is shipped locally in frontend/public/assets.
───────────────────────────────────────────────────────────────── */
const BG_IMAGE_URL = '/assets/hero-dependency-core.jpg';

function relativeScan(ts: string | null): string {
  if (!ts) return '2m ago';
  const minutes = Math.max(0, Math.round((Date.now() - new Date(ts).getTime()) / 60000));
  if (minutes < 1) return 'just now';
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  return `${Math.round(hours / 24)}d ago`;
}

function Icon({ name, className }: { name: string; className: string }) {
  return (
    <span className={`material-symbols-outlined ${className}`} aria-hidden="true">
      {name}
    </span>
  );
}

/* ─────────────────────────────────────────────────────────────────
   InlineHeader — floats over the hero image (z-30).
   Matches the <header> inside the design's hero div exactly.
───────────────────────────────────────────────────────────────── */
function InlineHeader() {
  const { currentRepo, activeView, setActiveView, searchQuery, setSearchQuery } = useAppStore();
  const [searchOpen, setSearchOpen] = useState(false);
  const searchRef = useRef<HTMLInputElement>(null);

  const repoLabel = currentRepo
    ? `${currentRepo.name} · ${currentRepo.branch}`
    : 'patchpilot-demo · main';

  const navItems: Array<{ id: typeof activeView; label: string }> = [
    { id: 'overview',  label: 'Overview' },
    { id: 'graph',     label: 'Dependency Graph' },
    { id: 'inspector', label: 'File Inspector' },
    { id: 'impact',    label: 'PR Impact' },
    { id: 'insights',  label: 'Insights' },
    { id: 'report',    label: 'Report' },
  ];

  return (
    <header className="relative z-30 h-[64px] px-gutter-xl flex items-center justify-between gap-gutter-lg">

      {/* Left: Brand Mark */}
      <button onClick={() => setActiveView('overview')} className="flex items-center gap-gutter-sm shrink-0">
        <div className="w-8 h-8 rounded-full bg-dark-surface-container/80 border border-dark-outline-variant/50 backdrop-blur-md flex items-center justify-center">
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

      {/* Center: Clean Nav Links with Active Underline */}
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

      {/* Right: Repo Badge + Search + Pill CTA */}
      <div className="flex items-center gap-gutter-md shrink-0">
        <div className="flex items-center gap-1.5 px-gutter-md py-1 rounded-full bg-dark-surface-container/75 backdrop-blur-md border border-dark-outline-variant/40">
          <span className="w-1.5 h-1.5 rounded-full bg-status-success" />
          <span className="font-mono text-mono-xs text-dark-on-surface whitespace-nowrap">
            {repoLabel}
          </span>
        </div>

        {searchOpen ? (
          <div className="flex items-center gap-1 pl-gutter-md pr-1 py-1 rounded-full bg-dark-surface-container-lowest border border-dark-secondary/50 w-44">
            <input
              ref={searchRef}
              autoFocus
              type="search"
              placeholder="Search…"
              value={searchQuery}
              onChange={e => setSearchQuery(e.target.value)}
              onKeyDown={e => e.key === 'Escape' && setSearchOpen(false)}
              className="flex-1 bg-transparent text-dark-on-surface font-mono text-mono-xs placeholder:text-dark-outline focus:outline-none min-w-0"
            />
            <button
              onClick={() => { setSearchOpen(false); setSearchQuery(''); }}
              aria-label="Close search"
              className="w-7 h-7 rounded-full flex items-center justify-center text-dark-outline hover:text-dark-on-surface"
            >
              <Icon name="close" className="text-[16px]" />
            </button>
          </div>
        ) : (
          <button
            type="button"
            aria-label="Search repository"
            onClick={() => setSearchOpen(true)}
            className="w-9 h-9 rounded-full bg-dark-surface-container/75 backdrop-blur-md border border-dark-outline-variant/40 flex items-center justify-center text-dark-on-surface-variant hover:text-dark-on-surface"
          >
            <Icon name="search" className="text-[18px]" />
          </button>
        )}

        <button
          onClick={() => setActiveView('graph')}
          className="inline-flex items-center gap-gutter-sm px-gutter-lg py-2 rounded-full bg-dark-surface-container-lowest/90 border border-dark-outline-variant/50 text-dark-on-surface hover:border-dark-secondary font-label text-label-md whitespace-nowrap"
        >
          <span className="font-label text-label-md">Open Graph</span>
          <Icon name="arrow_forward" className="text-[16px]" />
        </button>
      </div>
    </header>
  );
}

export function OverviewPage() {
  const {
    currentRepo, graphData,
    setCurrentRepo, setGraphData, setActiveView,
    setLoading, loading, setError, error, setRepositories,
  } = useAppStore();

  const [uploadProgress, setUploadProgress] = useState(0);
  const [uploading, setUploading] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const stats = {
    modules: currentRepo ? currentRepo.total_modules : 15,
    edges:   currentRepo ? currentRepo.total_dependencies : 20,
    cycles:  currentRepo ? currentRepo.circular_dependency_count : 0,
    scan:    currentRepo ? relativeScan(currentRepo.scan_timestamp) : '2m ago · 380ms',
  };

  /* ── actions ── */
  const handleLoadDemo = useCallback(async (nextView: 'graph' | 'impact') => {
    if (graphData) { setActiveView(nextView); return; }
    setLoading(true); setError(null);
    try {
      const repo = await api.loadDemo();
      setCurrentRepo(repo);
      setGraphData(await api.getGraph(repo.id));
      setActiveView(nextView);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load demo');
    } finally {
      setLoading(false);
    }
  }, [graphData, setCurrentRepo, setGraphData, setActiveView, setLoading, setError]);

  const handleFileUpload = useCallback(async (file: File) => {
    if (!file.name.endsWith('.zip')) { setError('Only ZIP archives are supported.'); return; }
    setUploading(true); setError(null); setUploadProgress(0);
    try {
      const repo = await api.uploadZip(file, setUploadProgress);
      setCurrentRepo(repo);
      setGraphData(await api.getGraph(repo.id));
      setRepositories(await api.listRepositories());
      setActiveView('graph');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Upload failed');
    } finally {
      setUploading(false);
    }
  }, [setCurrentRepo, setGraphData, setActiveView, setError, setRepositories]);

  const handleDrop = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    const f = e.dataTransfer.files[0];
    if (f) handleFileUpload(f);
  }, [handleFileUpload]);

  return (
    /* Mirrors the design's full-bleed atmospheric workspace hero. */
    <div
      className="flex-1 relative flex flex-col justify-between bg-dark-surface-container-lowest text-dark-on-surface overflow-hidden"
      onDrop={handleDrop}
      onDragOver={e => e.preventDefault()}
    >

      {/* Background 3D Dependency Core Visual */}
      <div className="absolute inset-0 pointer-events-none">
        <img
          src={BG_IMAGE_URL}
          alt="PATCHPILOT 3D dependency core suspended above a circuit island"
          className="w-full h-full object-cover object-right"
        />
        {/* Subtle left-side scrim only, keeping the sunlit upper-right rays and 3D core bright */}
        <div className="absolute inset-0 bg-gradient-to-r from-dark-surface-container-lowest/80 via-dark-surface-container-lowest/30 to-transparent" />
      </div>

      {/* FLOATING TOP NAVIGATION BAR */}
      <InlineHeader />

      {/* CENTER HERO CONTENT (Asymmetric Left Typography + Right 3D Core) */}
      <main className="relative z-20 flex-1 max-w-[1360px] w-full mx-auto px-gutter-xl flex items-center justify-between gap-gutter-xl">
        <div className="max-w-xl space-y-gutter-lg py-section">
          {/* Eyebrow Pill */}
          <div className="inline-flex items-center gap-2 px-gutter-md py-1 rounded-full bg-dark-surface-container/75 backdrop-blur-md border border-dark-outline-variant/40">
            <span className="w-1.5 h-1.5 rounded-full bg-dark-secondary" />
            <span className="font-mono text-mono-xs uppercase tracking-wider text-dark-on-surface-variant">
              Codebase Intelligence
            </span>
          </div>

          {/* Display Headline with Accent Highlight */}
          <h1 className="font-headline text-[52px] leading-tight tracking-tight font-semibold text-dark-on-surface">
            A Deeper<br />
            Perspective<br />
            <span className="text-dark-secondary">on Code Impact.</span>
          </h1>

          {/* Concise Description */}
          <p className="font-body text-[15px] leading-relaxed text-dark-on-surface-variant max-w-md text-pretty">
            Map every module dependency in{' '}
            <span className="font-mono text-dark-on-surface">
              {currentRepo ? currentRepo.name : 'patchpilot-demo'}
            </span>
            , trace blast radius across services, and catch breaking signature changes before they merge.
          </p>

          {/* Error banner */}
          {error && (
            <div className="flex items-start gap-2 p-3 rounded-xl bg-dark-error-container/20 border border-dark-error/40">
              <span className="text-dark-error font-label text-label-md font-semibold mt-0.5">Error:</span>
              <p className="font-body text-body-sm text-dark-error/90 flex-1">{error}</p>
              <button onClick={() => setError(null)} aria-label="Dismiss error" className="text-dark-error/60 hover:text-dark-error">
                <Icon name="close" className="text-[16px]" />
              </button>
            </div>
          )}

          {/* Dual Action Row */}
          <div className="flex items-center gap-gutter-lg pt-gutter-sm">
            {loading ? (
              <div className="inline-flex items-center gap-gutter-sm px-gutter-xl py-3 rounded-full bg-dark-secondary text-dark-on-secondary font-label text-label-lg font-semibold whitespace-nowrap">
                <LoadingSpinner size="sm" />
                <span>Loading…</span>
              </div>
            ) : (
              <button
                onClick={() => handleLoadDemo('graph')}
                className="inline-flex items-center gap-gutter-sm px-gutter-xl py-3 rounded-full bg-dark-secondary text-dark-on-secondary hover:opacity-90 font-label text-label-lg font-semibold whitespace-nowrap transition-opacity"
              >
                <span>Explore Graph</span>
                <Icon name="arrow_forward" className="text-[18px]" />
              </button>
            )}

            <button
              onClick={() => handleLoadDemo('impact')}
              className="inline-flex items-center gap-gutter-sm text-dark-on-surface hover:text-dark-secondary font-label text-label-md transition-colors whitespace-nowrap"
            >
              <span className="w-9 h-9 rounded-full border border-dark-outline-variant/60 bg-dark-surface-container/60 backdrop-blur-md flex items-center justify-center">
                <Icon name="bolt" className="text-[18px]" />
              </span>
              <span>Inspect PR #142 Impact</span>
            </button>

            {/* ZIP import for your own repository */}
            <input
              ref={fileInputRef}
              type="file"
              accept=".zip"
              className="hidden"
              onChange={e => { const f = e.target.files?.[0]; if (f) handleFileUpload(f); }}
            />
            <button
              onClick={() => uploading ? undefined : fileInputRef.current?.click()}
              className="inline-flex items-center gap-gutter-sm px-gutter-lg py-2.5 rounded-full border border-dark-secondary/50 bg-dark-secondary/10 text-dark-secondary hover:bg-dark-secondary/20 hover:border-dark-secondary font-label text-label-md font-semibold whitespace-nowrap transition-colors"
            >
              <Icon name={uploading ? 'progress_activity' : 'upload'} className="text-[17px]" />
              <span>{uploading ? `${uploadProgress}% uploading…` : 'Upload ZIP'}</span>
            </button>
          </div>
        </div>

        {/* Right-Edge Vertical Step Rail (01 / 02 / 03 / 04) */}
        <aside aria-label="Workspace views" className="hidden lg:flex flex-col items-center gap-gutter-md py-gutter-md px-2.5 rounded-full bg-dark-surface-container-lowest/85 backdrop-blur-md border border-dark-outline-variant/50">
          <button onClick={() => setActiveView('overview')} className="flex flex-col items-center gap-1.5">
            <span className="w-1.5 h-1.5 rounded-full bg-dark-secondary" />
            <span className="font-mono text-mono-xs text-dark-on-surface">01</span>
          </button>
          <button onClick={() => setActiveView('graph')} className="font-mono text-mono-xs text-dark-on-surface-variant hover:text-dark-on-surface">
            02
          </button>
          <button onClick={() => setActiveView('inspector')} className="font-mono text-mono-xs text-dark-on-surface-variant hover:text-dark-on-surface">
            03
          </button>
          <button onClick={() => setActiveView('impact')} className="font-mono text-mono-xs text-dark-on-surface-variant hover:text-dark-on-surface">
            04
          </button>
        </aside>
      </main>

      {/* BOTTOM GLASSMORPHIC 4-ITEM FEATURE DOCK */}
      <footer className="relative z-20 max-w-[1360px] w-full mx-auto px-gutter-xl pb-gutter-xl">
        <div className="grid grid-cols-4 gap-gutter-md p-gutter-lg rounded-xl bg-dark-surface-container/65 backdrop-blur-md border border-dark-outline-variant/40">
          <button onClick={() => setActiveView('graph')} className="flex items-center gap-gutter-md px-gutter-sm hover:opacity-90 transition-opacity">
            <Icon name="hub" className="text-[22px] text-dark-secondary shrink-0" />
            <div className="text-left">
              <div className="font-label text-label-md text-dark-on-surface">{stats.modules} Indexed Modules</div>
              <div className="font-mono text-mono-xs text-dark-outline">6 cluster boundaries</div>
            </div>
          </button>

          <button onClick={() => setActiveView('graph')} className="flex items-center gap-gutter-md px-gutter-sm border-l border-dark-outline-variant/30 hover:opacity-90 transition-opacity">
            <Icon name="share" className="text-[22px] text-dark-primary shrink-0" />
            <div className="text-left">
              <div className="font-label text-label-md text-dark-on-surface">{stats.edges} Mapped Edges</div>
              <div className="font-mono text-mono-xs text-dark-outline">{stats.cycles} circular cycles</div>
            </div>
          </button>

          <button onClick={() => setActiveView('inspector')} className="flex items-center gap-gutter-md px-gutter-sm border-l border-dark-outline-variant/30 hover:opacity-90 transition-opacity">
            <Icon name="shield_lock" className="text-[22px] text-impact-direct shrink-0" />
            <div className="text-left">
              <div className="font-label text-label-md text-dark-on-surface">AuthService.ts Hub</div>
              <div className="font-mono text-mono-xs text-dark-outline">4 dependents · 3 imports</div>
            </div>
          </button>

          <button onClick={() => setActiveView('impact')} className="flex items-center gap-gutter-md px-gutter-sm border-l border-dark-outline-variant/30 hover:opacity-90 transition-opacity">
            <Icon name="verified" className="text-[22px] text-status-success shrink-0" />
            <div className="text-left">
              <div className="font-label text-label-md text-dark-on-surface">Analysis Complete</div>
              <div className="font-mono text-mono-xs text-dark-outline tabular-nums">Scanned {stats.scan}</div>
            </div>
          </button>
        </div>
      </footer>

    </div>
  );
}
