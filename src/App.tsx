import React, { useState, useEffect, useCallback } from 'react';
import { Sidebar, NavItem } from '@/components/layout/Sidebar';
import { Header } from '@/components/layout/Header';
import { DropzoneCard } from '@/components/DropzoneCard';
import { StatsCards } from '@/components/StatsCards';
import { ValidationTable } from '@/components/ValidationTable';
import { RawTextViewerModal } from '@/components/RawTextViewerModal';
import { BatchHistoryView } from '@/components/BatchHistoryView';
import { TemplateRulesView } from '@/components/TemplateRulesView';
import { ImageToPdfView } from '@/components/ImageToPdfView';
import { TargetFileValidatorCard } from '@/components/TargetFileValidatorCard';
import { Card, CardHeader, CardTitle, CardContent } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { 
  DocumentRecord, 
  SpreadsheetRow, 
  BatchSummary, 
  BatchRowsResponse, 
  TemplateSummary,
  ReconciledRow,
  ReconciliationSummary
} from '@/types';
import { Toaster, toast } from 'sonner';
import { Plus, Play, Download, Layers, FileSpreadsheet, Settings } from 'lucide-react';

export function App() {
  const [currentTab, setCurrentTab] = useState<NavItem>('workbench');
  const [isDark, setIsDark] = useState<boolean>(() => {
    const saved = localStorage.getItem('theme');
    if (saved) return saved === 'dark';
    return false; // Light mode by default
  });

  const [batches, setBatches] = useState<BatchSummary[]>([]);
  const [activeBatchId, setActiveBatchId] = useState<string | null>(null);
  const [documents, setDocuments] = useState<DocumentRecord[]>([]);
  const [rowsResponse, setRowsResponse] = useState<BatchRowsResponse | null>(null);
  const [loadingBatch, setLoadingBatch] = useState(false);
  const [loadingRows, setLoadingRows] = useState(false);

  // Templates state
  const [templates, setTemplates] = useState<TemplateSummary[]>([]);
  const [activeTemplateId, setActiveTemplateId] = useState<string>('tpl_yesbank_settlement');

  // Reconciliation state
  const [reconciledRows, setReconciledRows] = useState<ReconciledRow[]>([]);
  const [reconciledTotal, setReconciledTotal] = useState<number>(0);
  const [reconciliationSummary, setReconciliationSummary] = useState<ReconciliationSummary | null>(null);
  const [isReconciling, setIsReconciling] = useState(false);
  const [activeReconFilter, setActiveReconFilter] = useState('ALL');
  const [reconActiveSheet, setReconActiveSheet] = useState('ALL');
  const [reconSearchTerm, setReconSearchTerm] = useState('');
  const [reconPage, setReconPage] = useState(0);

  const [inspectDoc, setInspectDoc] = useState<DocumentRecord | null>(null);
  const [isIntakeOpen, setIsIntakeOpen] = useState(false);

  // Raw rows pagination & search state
  const [activeSheet, setActiveSheet] = useState<string>('ALL');
  const [searchTerm, setSearchTerm] = useState<string>('');
  const [currentPage, setCurrentPage] = useState<number>(0);
  const pageSize = 50;

  // Sync dark mode class & persist preference
  useEffect(() => {
    if (isDark) {
      document.documentElement.classList.add('dark');
      localStorage.setItem('theme', 'dark');
    } else {
      document.documentElement.classList.remove('dark');
      localStorage.setItem('theme', 'light');
    }
  }, [isDark]);

  // Load templates
  const fetchTemplates = async () => {
    try {
      const res = await fetch('/api/templates');
      const data = await res.json();
      setTemplates(data.templates || []);
      if (data.templates && data.templates.length > 0 && !activeTemplateId) {
        const defaultTpl = data.templates.find((t: any) => t.is_default === 1);
        setActiveTemplateId(defaultTpl ? defaultTpl.id : data.templates[0].id);
      }
    } catch (e) {
      console.warn('Could not load templates:', e);
    }
  };

  // Load batches on initial render
  const fetchBatches = async (autoSelectLatest = true) => {
    try {
      const res = await fetch('/api/batches');
      if (!res.ok) throw new Error('Backend offline');
      const data = await res.json();
      setBatches(data.batches || []);

      if (autoSelectLatest && data.batches && data.batches.length > 0 && !activeBatchId) {
        setActiveBatchId(data.batches[0].id);
      }
    } catch (err) {
      console.warn('Backend connection issue:', err);
    }
  };

  // Fetch paginated raw spreadsheet rows
  const fetchRows = useCallback(async (batchId: string, search: string, sheet: string, offset: number) => {
    setLoadingRows(true);
    try {
      const params = new URLSearchParams({
        search: search.trim(),
        sheet: sheet,
        limit: String(pageSize),
        offset: String(offset),
      });
      const res = await fetch(`/api/batches/${batchId}/rows?${params.toString()}`);
      if (!res.ok) throw new Error('Failed to load spreadsheet rows');
      const data: BatchRowsResponse = await res.json();
      setRowsResponse(data);
    } catch (err: any) {
      console.error(err);
    } finally {
      setLoadingRows(false);
    }
  }, [pageSize]);

  // Fetch paginated reconciliation rows & summary
  const fetchReconciliation = useCallback(async (batchId: string, search: string, filterType: string, offset: number, sheet: string = 'ALL') => {
    try {
      const params = new URLSearchParams({
        search: search.trim(),
        filter: filterType,
        sheet: sheet,
        limit: String(pageSize),
        offset: String(offset),
      });
      const res = await fetch(`/api/batches/${batchId}/reconciliation?${params.toString()}`);
      if (!res.ok) return;
      const data = await res.json();
      setReconciledRows(data.rows || []);
      setReconciledTotal(data.total || 0);
      setReconciliationSummary(data.summary || null);
    } catch (err: any) {
      console.error(err);
    }
  }, [pageSize]);

  // Load active batch details & documents
  const fetchBatchDetails = useCallback(async (batchId: string) => {
    setLoadingBatch(true);
    try {
      const res = await fetch(`/api/batches/${batchId}`);
      if (!res.ok) throw new Error('Failed to load batch documents');
      const data = await res.json();
      setDocuments(data.documents || []);

      // Reset filters and fetch raw rows
      setActiveSheet('ALL');
      setSearchTerm('');
      setCurrentPage(0);
      await fetchRows(batchId, '', 'ALL', 0);

      // Fetch reconciliation results if available
      setReconSearchTerm('');
      setActiveReconFilter('ALL');
      setReconPage(0);
      await fetchReconciliation(batchId, '', 'ALL', 0);
    } catch (err: any) {
      console.error(err);
      toast.error('Could not load batch data');
    } finally {
      setLoadingBatch(false);
    }
  }, [fetchRows, fetchReconciliation]);

  useEffect(() => {
    fetchTemplates();
    fetchBatches();
  }, []);

  useEffect(() => {
    if (activeBatchId) {
      fetchBatchDetails(activeBatchId);
    } else {
      setDocuments([]);
      setRowsResponse(null);
      setReconciledRows([]);
      setReconciledTotal(0);
      setReconciliationSummary(null);
    }
  }, [activeBatchId, fetchBatchDetails]);

  const handleUploadSuccess = async (newBatchId: string) => {
    await fetchBatches(false);
    setActiveBatchId(newBatchId);
    setIsIntakeOpen(false);
  };

  const handleSearchRows = (newSearch: string, newSheet: string, newOffset: number) => {
    if (!activeBatchId) return;
    fetchRows(activeBatchId, newSearch, newSheet, newOffset);
  };

  const handleSearchReconciliation = (newSearch: string, newFilter: string, newOffset: number, newSheet: string = reconActiveSheet) => {
    if (!activeBatchId) return;
    setReconActiveSheet(newSheet);
    fetchReconciliation(activeBatchId, newSearch, newFilter, newOffset, newSheet);
  };

  // Run reconciliation engine
  const handleRunReconciliation = async () => {
    if (!activeBatchId) {
      toast.error('Select a batch first.');
      return;
    }

    setIsReconciling(true);
    try {
      const res = await fetch(`/api/batches/${activeBatchId}/reconcile`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ template_id: activeTemplateId })
      });

      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Reconciliation failed');

      toast.success(
        `Reconciled ${data.result.total_processed} records: ${data.result.clean_passes} Clean, ${data.result.total_observations} Observations`
      );

      // Refresh reconciliation rows
      await fetchReconciliation(activeBatchId, reconSearchTerm, activeReconFilter, 0);
    } catch (e: any) {
      toast.error(e.message || 'Reconciliation failed');
    } finally {
      setIsReconciling(false);
    }
  };

  // Download finalized Excel
  const handleExportExcel = () => {
    if (!activeBatchId) return;
    window.location.href = `/api/batches/${activeBatchId}/export-reconciliation`;
    toast.info('Downloading populated Excel workbook...');
  };

  const activeBatch = batches.find((b) => b.id === activeBatchId);
  const activeTemplate = templates.find((t) => t.id === activeTemplateId);
  const totalRecordCount = reconciledTotal > 0 ? reconciledTotal : (rowsResponse?.total ?? documents.length);

  return (
    <div className="flex h-screen w-screen overflow-hidden bg-slate-50 dark:bg-slate-950 text-slate-900 dark:text-slate-100 antialiased font-sans">
      <Toaster position="top-right" richColors theme={isDark ? 'dark' : 'light'} />

      {/* Main Sidebar */}
      <Sidebar
        currentTab={currentTab}
        onSelectTab={setCurrentTab}
        batchCount={batches.length}
        totalRecords={totalRecordCount}
      />

      {/* Primary Content Viewport */}
      <div className="flex-1 flex flex-col h-screen overflow-hidden">
        <Header
          title={
            currentTab === 'workbench'
              ? 'Settlement Ingestion & Rule Validation Engine'
              : currentTab === 'history'
              ? 'Batch Archive'
              : currentTab === 'templates'
              ? 'Template Rule Configurator'
              : 'System Settings'
          }
          subtitle={
            activeBatch 
              ? `Active Batch: ${activeBatch.name} • Active Template: ${activeTemplate?.name || 'YesBank Settlement'}` 
              : undefined
          }
          isDark={isDark}
          onToggleTheme={() => setIsDark((prev) => !prev)}
          onRefresh={() => {
            fetchTemplates();
            fetchBatches();
            if (activeBatchId) {
              fetchBatchDetails(activeBatchId);
            }
            toast.success('Synced database records');
          }}
          isRefreshing={loadingBatch || loadingRows || isReconciling}
        />

        <main className="flex-1 overflow-y-auto p-5 sm:p-6 space-y-4">
          {/* TAB 1: WORKBENCH */}
          {currentTab === 'workbench' && (
            <div className="max-w-7xl mx-auto space-y-4">
              {/* Batch & Template Switcher Toolbar */}
              <div className="flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-3 bg-white dark:bg-slate-900 p-3 rounded-xl border border-slate-200 dark:border-slate-800 shadow-xs">
                <div className="flex flex-wrap items-center gap-3">
                  {/* Batch Selector */}
                  <div className="flex items-center gap-2">
                    <span className="text-[11px] font-semibold text-slate-500 uppercase tracking-wider">
                      Batch:
                    </span>
                    {batches.length > 0 ? (
                      <select
                        value={activeBatchId || ''}
                        onChange={(e) => setActiveBatchId(e.target.value)}
                        className="text-xs font-medium px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-200 focus:outline-none focus:ring-1 focus:ring-slate-400 cursor-pointer"
                      >
                        {batches.map((b) => (
                          <option key={b.id} value={b.id}>
                            {b.name} ({b.total_documents || 0} docs, {b.total_rows || 0} rows)
                          </option>
                        ))}
                      </select>
                    ) : (
                      <span className="text-xs text-slate-400 italic">No batches created</span>
                    )}
                  </div>

                  {/* Template Selector */}
                  <div className="flex items-center gap-2 border-l border-slate-200 dark:border-slate-800 pl-3">
                    <span className="text-[11px] font-semibold text-slate-500 uppercase tracking-wider">
                      Template:
                    </span>
                    <select
                      value={activeTemplateId}
                      onChange={(e) => setActiveTemplateId(e.target.value)}
                      className="text-xs font-semibold px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-200 focus:outline-none focus:ring-1 focus:ring-slate-400 cursor-pointer"
                    >
                      {templates.map((t) => (
                        <option key={t.id} value={t.id}>
                          {t.name} {t.is_default === 1 ? '(Default)' : ''}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                {/* Primary Actions */}
                <div className="flex items-center gap-2">
                  <Button
                    size="sm"
                    onClick={handleRunReconciliation}
                    disabled={isReconciling || !activeBatchId}
                    className="h-8 text-xs gap-1.5 bg-emerald-600 hover:bg-emerald-700 text-white font-medium"
                  >
                    <Play className="h-3 w-3 fill-white" />
                    <span>{isReconciling ? 'Validating...' : 'Run Reconciliation'}</span>
                  </Button>

                  <Button
                    variant="outline"
                    size="sm"
                    onClick={handleExportExcel}
                    disabled={reconciledTotal === 0}
                    className="h-8 text-xs gap-1.5 text-slate-700 dark:text-slate-200 border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800"
                    title="Export filled Excel with the 5 audit columns"
                  >
                    <Download className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-400" />
                    <span>Export Excel</span>
                  </Button>

                  <Button
                    variant={isIntakeOpen ? 'secondary' : 'default'}
                    size="sm"
                    onClick={() => setIsIntakeOpen((prev) => !prev)}
                    className="h-8 gap-1.5 text-xs"
                  >
                    <Plus className={`h-3.5 w-3.5 transition-transform ${isIntakeOpen ? 'rotate-45' : ''}`} />
                    <span>{isIntakeOpen ? 'Close Intake' : 'Upload Batch'}</span>
                  </Button>
                </div>
              </div>

              {/* Collapsible Dropzone Intake Card */}
              {isIntakeOpen && (
                <DropzoneCard
                  onUploadSuccess={handleUploadSuccess}
                  isOpen={true}
                  onToggleOpen={() => setIsIntakeOpen(false)}
                />
              )}

              {/* Target Workbook Validator & Populator */}
              <TargetFileValidatorCard
                batchId={activeBatchId}
                activeTemplateId={activeTemplateId}
                activeTemplateName={activeTemplate?.name || 'YesBank Settlement'}
                onValidationSuccess={async () => {
                  if (activeBatchId) {
                    await fetchReconciliation(activeBatchId, reconSearchTerm, activeReconFilter, 0);
                  }
                }}
              />

              {/* KPI Metrics */}
              <StatsCards 
                documents={documents} 
                rowsResponse={rowsResponse} 
                totalRows={reconciledTotal > 0 ? reconciledTotal : activeBatch?.total_rows}
              />

              {/* Main Explorer Table */}
              {loadingBatch ? (
                <div className="h-64 flex flex-col items-center justify-center text-slate-400 bg-white/60 dark:bg-slate-900/60 rounded-2xl border border-slate-200 dark:border-slate-800">
                  <div className="h-5 w-5 border-2 border-slate-400 border-t-transparent rounded-full animate-spin mb-2" />
                  <span className="text-xs">Loading records from SQLite...</span>
                </div>
              ) : documents.length === 0 && (!rowsResponse || rowsResponse.total === 0) ? (
                <Card className="p-12 text-center text-slate-400">
                  <Layers className="h-7 w-7 mx-auto mb-2 opacity-30" />
                  <h4 className="text-sm font-semibold text-slate-700 dark:text-slate-300">
                    No Staged Records
                  </h4>
                  <p className="text-xs mt-1 text-slate-500 max-w-sm mx-auto">
                    Click "Upload Batch" above to stage your settlement files and extract all records into local SQLite.
                  </p>
                  <Button
                    size="sm"
                    onClick={() => setIsIntakeOpen(true)}
                    className="mt-4 h-8 text-xs font-medium"
                  >
                    Open Batch Intake
                  </Button>
                </Card>
              ) : (
                <ValidationTable
                  documents={documents}
                  rowsResponse={rowsResponse}
                  onInspectDocument={(doc) => setInspectDoc(doc)}
                  onSearchRows={handleSearchRows}
                  activeSheet={activeSheet}
                  setActiveSheet={setActiveSheet}
                  searchTerm={searchTerm}
                  setSearchTerm={setSearchTerm}
                  currentPage={currentPage}
                  onPageChange={setCurrentPage}
                  pageSize={pageSize}
                  loadingRows={loadingRows}
                  reconciledRows={reconciledRows}
                  reconciledTotal={reconciledTotal}
                  reconciliationSummary={reconciliationSummary}
                  onSearchReconciliation={handleSearchReconciliation}
                  activeReconFilter={activeReconFilter}
                  setActiveReconFilter={setActiveReconFilter}
                  reconSearchTerm={reconSearchTerm}
                  setReconSearchTerm={setReconSearchTerm}
                  reconSheet={reconActiveSheet}
                  reconPage={reconPage}
                  onReconPageChange={setReconPage}
                  onRunReconciliation={handleRunReconciliation}
                  isReconciling={isReconciling}
                  onExportExcel={handleExportExcel}
                />
              )}
            </div>
          )}

          {/* TAB: IMAGE TO PDF */}
          {currentTab === 'img2pdf' && (
            <div className="max-w-5xl mx-auto">
              <ImageToPdfView />
            </div>
          )}

          {/* TAB 2: BATCH HISTORY */}
          {currentTab === 'history' && (
            <div className="max-w-5xl mx-auto">
              <BatchHistoryView
                batches={batches}
                onSelectBatch={(id) => {
                  setActiveBatchId(id);
                  setCurrentTab('workbench');
                }}
                onRefresh={fetchBatches}
              />
            </div>
          )}

          {/* TAB 3: TEMPLATE RULES */}
          {currentTab === 'templates' && (
            <div className="max-w-6xl mx-auto">
              <TemplateRulesView />
            </div>
          )}

          {/* TAB 4: SETTINGS */}
          {currentTab === 'settings' && (
            <div className="max-w-4xl mx-auto space-y-4">
              <Card>
                <CardHeader className="p-5 border-b border-slate-200 dark:border-slate-800">
                  <CardTitle>Local Configuration</CardTitle>
                  <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                    Storage, OCR and reconciliation engine parameters.
                  </p>
                </CardHeader>
                <CardContent className="p-5">
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs font-mono">
                    <div className="p-3 rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-800/40">
                      <span className="text-[10px] text-slate-400 uppercase font-sans font-semibold block mb-0.5">
                        Database Path
                      </span>
                      <p className="text-slate-700 dark:text-slate-300 truncate">./data/settlements.db</p>
                    </div>
                    <div className="p-3 rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-800/40">
                      <span className="text-[10px] text-slate-400 uppercase font-sans font-semibold block mb-0.5">
                        OCR Engine
                      </span>
                      <p className="text-emerald-600 dark:text-emerald-400 font-semibold font-sans">
                        Tesseract OCR (Cross-Platform)
                      </p>
                    </div>
                    <div className="p-3 rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-800/40">
                      <span className="text-[10px] text-slate-400 uppercase font-sans font-semibold block mb-0.5">
                        Active Composite Key
                      </span>
                      <p className="text-slate-700 dark:text-slate-300 font-sans">
                        Account No × Receipt No × Customer Name
                      </p>
                    </div>
                    <div className="p-3 rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-800/40">
                      <span className="text-[10px] text-slate-400 uppercase font-sans font-semibold block mb-0.5">
                        Validated Output Columns
                      </span>
                      <p className="text-slate-700 dark:text-slate-300">
                        Actual Deposit, Cancelled Date, Caps Status, NCH, Remarks
                      </p>
                    </div>
                  </div>
                </CardContent>
              </Card>
            </div>
          )}
        </main>
      </div>

      {/* Document Transcript Modal */}
      <RawTextViewerModal
        document={inspectDoc}
        onClose={() => setInspectDoc(null)}
      />
    </div>
  );
}
