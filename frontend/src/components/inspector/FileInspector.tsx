import React from 'react';
import {
  FileCode, ArrowDownLeft, ArrowUpRight, FlaskConical,
  Code2, Zap, ChevronRight, Package, TestTube2,
} from 'lucide-react';
import { useAppStore } from '../../store/appStore';
import { api } from '../../services/api';
import { CATEGORY_COLORS } from '../../utils/graphUtils';
import { Button } from '../ui/Button';
import { Badge } from '../ui/Badge';

function FileTypeIcon({ fileType }: { fileType: string }) {
  const colors: Record<string, string> = {
    typescript: 'text-[#4CD7F6]',
    tsx: 'text-[#4CD7F6]',
    javascript: 'text-[#F59E0B]',
    jsx: 'text-[#F59E0B]',
    python: 'text-[#10B981]',
  };
  return <span className={`font-mono text-[11px] font-semibold ${colors[fileType] ?? 'text-dark-outline'}`}>
    {fileType.toUpperCase()}
  </span>;
}

export function FileInspector() {
  const {
    selectedFileInfo, currentRepo, graphData,
    setImpactTarget, setImpactMode, setImpactSummary,
    setSelectedFileId, setActiveView, setLoading, setError,
    impactMode, impactSummary,
  } = useAppStore();

  if (!selectedFileInfo) {
    return (
      <div className="flex flex-col items-center justify-center h-full gap-3 px-4 text-center">
        <FileCode className="text-dark-outline/40" size={32} />
        <div>
          <p className="font-title font-semibold text-dark-on-surface text-[13px]">No file selected</p>
          <p className="text-dark-outline font-body text-[12px] mt-1">Click a node in the graph to inspect it</p>
        </div>
      </div>
    );
  }

  const info = selectedFileInfo;
  const categoryColor = CATEGORY_COLORS[info.category] ?? '#4A4455';

  // Imports are this file's OUTGOING dependencies (A imports B => edge A -> B).
  // "Used by" is the incoming edge count, derived from the graph data.
  const usedByCount = graphData
    ? graphData.edges.filter(e => e.target === info.id).length
    : 0;

  const impactStatus = impactMode && impactSummary ? (
    info.id === impactSummary.changed_file_id ? 'Changed File'
    : impactSummary.directly_affected.some(f => f.file_id === info.id) ? 'Direct Impact'
    : impactSummary.indirectly_affected.some(f => f.file_id === info.id) ? 'Indirect Impact'
    : impactSummary.related_tests.some(f => f.file_id === info.id) ? 'Related Test'
    : 'Unaffected'
  ) : null;

  const handleAnalyzeImpact = async () => {
    if (!currentRepo) return;
    setLoading(true);
    setError(null);
    try {
      const result = await api.computeImpact(currentRepo.id, info.id);
      setImpactTarget(info.id);
      setImpactSummary(result);
      setImpactMode(true);
      setActiveView('impact');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Impact analysis failed');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="flex flex-col h-full overflow-hidden">
      {/* Header */}
      <div className="p-3 border-b border-dark-outline-variant/30 shrink-0">
        <div className="flex items-start justify-between gap-2 mb-1.5">
          <div className="flex items-center gap-2 min-w-0">
            <div className="w-5 h-5 rounded flex items-center justify-center shrink-0" style={{ backgroundColor: categoryColor + '30' }}>
              <FileCode size={12} style={{ color: categoryColor }} />
            </div>
            <span className="font-mono text-[13px] text-dark-on-surface font-semibold truncate">{info.name}</span>
          </div>
          <span
            className="px-2 py-0.5 rounded-full border font-label text-[11px] shrink-0"
            style={{ color: categoryColor, borderColor: categoryColor + '50', backgroundColor: categoryColor + '15' }}
          >
            {info.category}
          </span>
        </div>
        <p className="font-mono text-[10px] text-dark-outline truncate mb-2">{info.path}</p>
        <div className="flex items-center justify-between">
          <FileTypeIcon fileType={info.file_type} />
          {impactStatus && (
            <span className="px-2 py-0.5 rounded-full bg-dark-surface-container-lowest text-dark-primary border border-impact-changed/40 font-label text-[11px]">
              {impactStatus}
            </span>
          )}
        </div>
      </div>

      {/* Stats */}
      <div className="grid grid-cols-2 gap-2 p-3 border-b border-dark-outline-variant/30 shrink-0">
        <div className="p-2 rounded-md bg-dark-surface-container border border-dark-outline-variant/30">
          <div className="font-label text-[11px] text-dark-outline mb-0.5 flex items-center gap-1">
            <ArrowUpRight size={10} /> Imports
          </div>
          <div className="font-mono text-[18px] text-dark-on-surface tabular-nums font-semibold">{info.imports.length}</div>
          <div className="font-body text-[11px] text-dark-outline">dependencies (outgoing)</div>
        </div>
        <div className="p-2 rounded-md bg-dark-surface-container border border-dark-outline-variant/30">
          <div className="font-label text-[11px] text-dark-outline mb-0.5 flex items-center gap-1">
            <ArrowDownLeft size={10} /> Used by
          </div>
          <div className="font-mono text-[18px] text-dark-on-surface tabular-nums font-semibold">{usedByCount}</div>
          <div className="font-body text-[11px] text-dark-outline">dependents (incoming)</div>
        </div>
        <div className="p-2 rounded-md bg-dark-surface-container border border-dark-outline-variant/30 col-span-2 flex justify-between">
          <div>
            <div className="font-label text-[11px] text-dark-outline">Lines</div>
            <div className="font-mono text-[13px] text-dark-on-surface">{info.line_count.toLocaleString()}</div>
          </div>
          <div>
            <div className="font-label text-[11px] text-dark-outline">Size</div>
            <div className="font-mono text-[13px] text-dark-on-surface">{(info.size_bytes / 1024).toFixed(1)} KB</div>
          </div>
          <div>
            <div className="font-label text-[11px] text-dark-outline">Exports</div>
            <div className="font-mono text-[13px] text-dark-on-surface">{info.exports.length}</div>
          </div>
          <div>
            <div className="font-label text-[11px] text-dark-outline">Test</div>
            <div className="font-mono text-[13px] text-dark-on-surface">{info.is_test ? 'Yes' : 'No'}</div>
          </div>
        </div>
      </div>

      {/* Content */}
      <div className="flex-1 overflow-y-auto p-3 space-y-4">
        {/* Imports */}
        {info.imports.length > 0 && (
          <section>
            <h3 className="font-label text-[11px] uppercase tracking-wider text-dark-outline mb-2">
              Imported Modules ({info.imports.length})
            </h3>
            <div className="space-y-1">
              {info.imports.slice(0, 10).map((imp) => (
                <button
                  key={imp}
                  onClick={() => setSelectedFileId(imp)}
                  className="w-full flex items-center gap-1.5 px-2 py-1 rounded text-left hover:bg-dark-surface-container group"
                >
                  <Package size={10} className="text-dark-outline shrink-0" />
                  <span className="font-mono text-[11px] text-dark-on-surface-variant group-hover:text-dark-on-surface truncate">{imp.split('/').pop()}</span>
                  <ChevronRight size={10} className="text-dark-outline/0 group-hover:text-dark-outline ml-auto shrink-0" />
                </button>
              ))}
              {info.imports.length > 10 && (
                <p className="font-label text-[11px] text-dark-outline px-2">+{info.imports.length - 10} more</p>
              )}
            </div>
          </section>
        )}

        {/* Exports */}
        {info.exports.length > 0 && (
          <section>
            <h3 className="font-label text-[11px] uppercase tracking-wider text-dark-outline mb-2">
              Exported Symbols ({info.exports.length})
            </h3>
            <div className="flex flex-wrap gap-1">
              {info.exports.slice(0, 12).map((exp) => (
                <span key={exp} className="px-2 py-0.5 rounded bg-dark-surface-container border border-dark-outline-variant/30 font-mono text-[10px] text-dark-on-surface-variant">
                  {exp}
                </span>
              ))}
              {info.exports.length > 12 && (
                <span className="px-2 py-0.5 rounded bg-dark-surface-container border border-dark-outline-variant/30 font-mono text-[10px] text-dark-outline">
                  +{info.exports.length - 12}
                </span>
              )}
            </div>
          </section>
        )}
      </div>

      {/* Actions */}
      <div className="p-3 border-t border-dark-outline-variant/30 space-y-2 shrink-0">
        <Button
          variant="secondary"
          size="sm"
          className="w-full"
          onClick={handleAnalyzeImpact}
        >
          <Zap size={13} />
          Analyze Change Impact
        </Button>
        <Button
          variant="ghost"
          size="sm"
          className="w-full border border-dark-outline-variant/40"
          onClick={() => setActiveView('inspector')}
        >
          <Code2 size={13} />
          View Full Details
        </Button>
      </div>
    </div>
  );
}
