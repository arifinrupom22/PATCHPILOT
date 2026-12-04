import React, { useState, useEffect } from 'react';
import {
  FileCode, Search, ArrowDownLeft, ArrowUpRight,
  Zap, Package, ChevronRight, TestTube,
} from 'lucide-react';
import { useAppStore } from '../store/appStore';
import { api } from '../services/api';
import { LoadingSpinner } from '../components/ui/LoadingSpinner';
import { EmptyState } from '../components/ui/EmptyState';
import { CATEGORY_COLORS } from '../utils/graphUtils';
import type { FileInfo } from '../types/api';

export function InspectorPage() {
  const { currentRepo, graphData, setActiveView, setImpactSummary, setImpactMode, setImpactTarget, setError } = useAppStore();
  const [files, setFiles] = useState<FileInfo[]>([]);
  const [selected, setSelected] = useState<FileInfo | null>(null);
  const [search, setSearch] = useState('');
  const [loading, setLoading] = useState(false);
  const [analyzing, setAnalyzing] = useState(false);

  useEffect(() => {
    if (!currentRepo) return;
    setLoading(true);
    api.listFiles(currentRepo.id)
      .then(setFiles)
      .catch(() => setFiles([]))
      .finally(() => setLoading(false));
  }, [currentRepo]);

  const filtered = files.filter(f =>
    !search || f.name.toLowerCase().includes(search.toLowerCase()) || f.path.toLowerCase().includes(search.toLowerCase())
  );

  const handleAnalyze = async (file: FileInfo) => {
    if (!currentRepo) return;
    setAnalyzing(true);
    try {
      const result = await api.computeImpact(currentRepo.id, file.id);
      setImpactSummary(result);
      setImpactMode(true);
      setImpactTarget(file.id);
      setActiveView('impact');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Analysis failed');
    } finally {
      setAnalyzing(false);
    }
  };

  if (!currentRepo) {
    return (
      <div className="flex-1 flex items-center justify-center atmospheric-bg">
        <EmptyState
          icon={<FileCode size={48} />}
          title="No repository loaded"
          action={<button onClick={() => setActiveView('overview')} className="px-4 py-2 rounded-full bg-dark-secondary text-dark-on-secondary font-label text-[12px] font-semibold">Go to Overview</button>}
        />
      </div>
    );
  }

  return (
    <div className="flex-1 flex overflow-hidden">
      {/* File list */}
      <aside className="w-72 shrink-0 bg-dark-surface-container-low/80 backdrop-blur-md border-r border-dark-outline-variant/40 flex flex-col">
        <div className="p-3 border-b border-dark-outline-variant/30">
          <div className="flex items-center justify-between mb-2">
            <span className="font-title font-semibold text-[13px] text-dark-on-surface">Files</span>
            <span className="font-mono text-[11px] text-dark-outline">{files.length}</span>
          </div>
          <div className="relative">
            <Search size={12} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-dark-outline pointer-events-none" />
            <input
              type="search"
              placeholder="Search files..."
              value={search}
              onChange={e => setSearch(e.target.value)}
              className="w-full pl-7 pr-2 py-1 rounded-full bg-dark-surface-container-lowest border border-dark-outline-variant/40 text-dark-on-surface font-mono text-[11px] placeholder:text-dark-outline focus:border-dark-secondary focus:outline-none"
            />
          </div>
        </div>
        {loading ? (
          <div className="flex items-center justify-center py-8"><LoadingSpinner /></div>
        ) : (
          <div className="flex-1 overflow-y-auto py-1 px-2 space-y-0.5">
            {filtered.map(file => {
              const col = CATEGORY_COLORS[file.category] ?? '#4A4455';
              const isActive = selected?.id === file.id;
              return (
                <button
                  key={file.id}
                  onClick={() => setSelected(file)}
                  className={`w-full flex items-center gap-2 px-2 py-1.5 rounded text-left transition-colors ${
                    isActive ? 'bg-dark-primary-container/25 border border-dark-primary/30' : 'hover:bg-dark-surface-container border border-transparent'
                  }`}
                >
                  <span className="w-2 h-2 rounded-full shrink-0" style={{ backgroundColor: col }} />
                  <div className="min-w-0 flex-1">
                    <div className="font-mono text-[11px] text-dark-on-surface-variant truncate">{file.name}</div>
                    <div className="font-mono text-[9px] text-dark-outline/60 truncate">{file.category}</div>
                  </div>
                  {file.is_test && <TestTube size={10} className="text-status-success shrink-0" />}
                </button>
              );
            })}
          </div>
        )}
      </aside>

      {/* Detail */}
      <main className="flex-1 overflow-y-auto atmospheric-bg">
        {!selected ? (
          <div className="flex items-center justify-center h-full">
            <EmptyState icon={<FileCode size={40} />} title="Select a file" description="Choose a file from the list to inspect its details." />
          </div>
        ) : (
          <div className="max-w-2xl mx-auto px-6 py-8">
            <div className="flex items-start justify-between gap-4 mb-6">
              <div>
                <div className="flex items-center gap-2 mb-1">
                  <div className="w-6 h-6 rounded flex items-center justify-center" style={{ backgroundColor: (CATEGORY_COLORS[selected.category] ?? '#4A4455') + '30' }}>
                    <FileCode size={14} style={{ color: CATEGORY_COLORS[selected.category] ?? '#4A4455' }} />
                  </div>
                  <h1 className="font-mono font-semibold text-[18px] text-dark-on-surface">{selected.name}</h1>
                  <span
                    className="px-2 py-0.5 rounded-full border font-label text-[11px]"
                    style={{ color: CATEGORY_COLORS[selected.category] ?? '#4A4455', borderColor: (CATEGORY_COLORS[selected.category] ?? '#4A4455') + '50', backgroundColor: (CATEGORY_COLORS[selected.category] ?? '#4A4455') + '15' }}
                  >{selected.category}</span>
                </div>
                <p className="font-mono text-[11px] text-dark-outline">{selected.path}</p>
              </div>
              <button
                onClick={() => handleAnalyze(selected)}
                disabled={analyzing}
                className="flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-dark-secondary text-dark-on-secondary font-label text-[12px] font-semibold hover:opacity-90 transition-opacity disabled:opacity-50 whitespace-nowrap"
              >
                {analyzing ? <LoadingSpinner size="sm" /> : <Zap size={13} />}
                Analyze Impact
              </button>
            </div>

            <div className="grid grid-cols-4 gap-3 mb-6">
              {[
                { label: 'File Type', val: selected.file_type.toUpperCase() },
                { label: 'Lines', val: selected.line_count.toLocaleString() },
                { label: 'Size', val: `${(selected.size_bytes / 1024).toFixed(1)} KB` },
                { label: 'Is Test', val: selected.is_test ? 'Yes' : 'No' },
              ].map(({ label, val }) => (
                <div key={label} className="p-3 rounded-xl bg-dark-surface-container border border-dark-outline-variant/30">
                  <div className="font-label text-[11px] text-dark-outline mb-1">{label}</div>
                  <div className="font-mono text-[13px] text-dark-on-surface font-semibold">{val}</div>
                </div>
              ))}
            </div>

            {selected.imports.length > 0 && (
              <section className="mb-6">
                <h2 className="font-title font-semibold text-[14px] text-dark-on-surface mb-3 flex items-center gap-2">
                  <ArrowUpRight size={14} className="text-dark-outline" /> Imports ({selected.imports.length})
                </h2>
                <div className="space-y-1">
                  {selected.imports.map(imp => (
                    <div key={imp} className="flex items-center gap-2 px-3 py-2 rounded-lg bg-dark-surface-container border border-dark-outline-variant/30">
                      <Package size={11} className="text-dark-outline shrink-0" />
                      <span className="font-mono text-[12px] text-dark-on-surface-variant truncate">{imp}</span>
                    </div>
                  ))}
                </div>
              </section>
            )}

            {selected.exports.length > 0 && (
              <section>
                <h2 className="font-title font-semibold text-[14px] text-dark-on-surface mb-3 flex items-center gap-2">
                  <ArrowDownLeft size={14} className="text-dark-outline" /> Exports ({selected.exports.length})
                </h2>
                <div className="flex flex-wrap gap-2">
                  {selected.exports.map(exp => (
                    <span key={exp} className="px-3 py-1 rounded-lg bg-dark-surface-container border border-dark-outline-variant/30 font-mono text-[12px] text-dark-on-surface-variant">
                      {exp}
                    </span>
                  ))}
                </div>
              </section>
            )}
          </div>
        )}
      </main>
    </div>
  );
}
