import React, { useState, useMemo, useEffect } from 'react';
import { 
  Search, 
  Eye, 
  FileText, 
  Mail, 
  FileSpreadsheet, 
  Image as ImageIcon, 
  File,
  Layers,
  ChevronLeft,
  ChevronRight,
  Filter,
  Download,
  Play,
  CheckCircle2,
  AlertTriangle,
  Clock,
  ShieldAlert,
  Users,
  Calendar
} from 'lucide-react';
import { 
  Table, 
  TableHeader, 
  TableHead, 
  TableBody, 
  TableRow, 
  TableCell 
} from '@/components/ui/table';
import { Card } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { 
  DocumentRecord, 
  SpreadsheetRow, 
  BatchRowsResponse, 
  ReconciledRow, 
  ReconciliationSummary 
} from '@/types';
import { formatBytes } from '@/lib/utils';

interface ValidationTableProps {
  documents: DocumentRecord[];
  rowsResponse: BatchRowsResponse | null;
  onInspectDocument: (doc: DocumentRecord) => void;
  onSearchRows: (searchTerm: string, sheetName: string, offset: number) => void;
  activeSheet: string;
  setActiveSheet: (sheet: string) => void;
  searchTerm: string;
  setSearchTerm: (term: string) => void;
  currentPage: number;
  onPageChange: (newPage: number) => void;
  pageSize: number;
  loadingRows?: boolean;

  // Reconciliation props
  reconciledRows: ReconciledRow[];
  reconciledTotal: number;
  reconciliationSummary: ReconciliationSummary | null;
  onSearchReconciliation: (search: string, filterType: string, offset: number, sheet?: string) => void;
  activeReconFilter: string;
  setActiveReconFilter: (filter: string) => void;
  reconSearchTerm: string;
  setReconSearchTerm: (term: string) => void;
  reconSheet?: string;
  reconPage: number;
  onReconPageChange: (newPage: number) => void;
  onRunReconciliation: () => void;
  isReconciling: boolean;
  onExportExcel: () => void;
}

export function ValidationTable({
  documents,
  rowsResponse,
  onInspectDocument,
  onSearchRows,
  activeSheet,
  setActiveSheet,
  searchTerm,
  setSearchTerm,
  currentPage,
  onPageChange,
  pageSize,
  loadingRows = false,
  reconciledRows,
  reconciledTotal,
  reconciliationSummary,
  onSearchReconciliation,
  activeReconFilter,
  setActiveReconFilter,
  reconSearchTerm,
  setReconSearchTerm,
  reconSheet = 'ALL',
  reconPage,
  onReconPageChange,
  onRunReconciliation,
  isReconciling,
  onExportExcel
}: ValidationTableProps) {
  // Tabs: 'reconciled' | 'rows' | 'documents'
  const [activeTab, setActiveTab] = useState<'reconciled' | 'rows' | 'documents'>(
    reconciledTotal > 0 ? 'reconciled' : 'rows'
  );

  useEffect(() => {
    if (reconciledTotal > 0 && activeTab === 'rows') {
      setActiveTab('reconciled');
    }
  }, [reconciledTotal]);
  const [docSearch, setDocSearch] = useState('');
  const [docTypeFilter, setDocTypeFilter] = useState('ALL');

  // Filter documents
  const filteredDocs = useMemo(() => {
    return documents.filter((doc) => {
      const matchSearch = !docSearch || doc.file_name.toLowerCase().includes(docSearch.toLowerCase());
      const ext = doc.file_type.toLowerCase();
      const matchType = docTypeFilter === 'ALL' ||
        (docTypeFilter === 'PDF' && ext === 'pdf') ||
        (docTypeFilter === 'EMAIL' && ['eml', 'msg'].includes(ext)) ||
        (docTypeFilter === 'EXCEL' && ['xlsx', 'xls', 'csv'].includes(ext)) ||
        (docTypeFilter === 'IMAGE' && ['png', 'jpg', 'jpeg', 'webp'].includes(ext));
      return matchSearch && matchType;
    });
  }, [documents, docSearch, docTypeFilter]);

  // Extract dynamic columns from current page of spreadsheet rows
  const dynamicColumns = useMemo(() => {
    if (!rowsResponse || !rowsResponse.rows || rowsResponse.rows.length === 0) return [];
    const colSet = new Set<string>();
    rowsResponse.rows.forEach((r) => {
      if (r.row_data && typeof r.row_data === 'object') {
        Object.keys(r.row_data).forEach((k) => colSet.add(k));
      }
    });
    return Array.from(colSet);
  }, [rowsResponse]);

  const totalRawRows = rowsResponse?.total ?? 0;
  const rawTotalPages = Math.ceil(totalRawRows / pageSize) || 1;
  const reconTotalPages = Math.ceil(reconciledTotal / pageSize) || 1;

  const getFormatBadge = (ext: string) => {
    const e = ext.toLowerCase();
    if (e === 'eml' || e === 'msg') {
      return (
        <span className="inline-flex items-center gap-1 font-mono text-[10px] text-amber-600 dark:text-amber-400 bg-amber-500/10 px-1.5 py-0.5 rounded border border-amber-500/20">
          <Mail className="h-3 w-3" />
          {e.toUpperCase()}
        </span>
      );
    }
    if (e === 'pdf') {
      return (
        <span className="inline-flex items-center gap-1 font-mono text-[10px] text-rose-600 dark:text-rose-400 bg-rose-500/10 px-1.5 py-0.5 rounded border border-rose-500/20">
          <FileText className="h-3 w-3" />
          PDF
        </span>
      );
    }
    if (['xlsx', 'xls', 'csv'].includes(e)) {
      return (
        <span className="inline-flex items-center gap-1 font-mono text-[10px] text-emerald-600 dark:text-emerald-400 bg-emerald-500/10 px-1.5 py-0.5 rounded border border-emerald-500/20">
          <FileSpreadsheet className="h-3 w-3" />
          {e.toUpperCase()}
        </span>
      );
    }
    return (
      <span className="inline-flex items-center gap-1 font-mono text-[10px] text-blue-600 dark:text-blue-400 bg-blue-500/10 px-1.5 py-0.5 rounded border border-blue-500/20">
        <ImageIcon className="h-3 w-3" />
        {e.toUpperCase()}
      </span>
    );
  };

  const getObservationBadge = (obsType: string) => {
    switch (obsType) {
      case 'CLEAN':
      case 'CANCELLED_CLEAN':
        return (
          <span className="inline-flex items-center gap-1 text-[10px] font-semibold text-emerald-700 dark:text-emerald-300 bg-emerald-50 dark:bg-emerald-950/60 px-2 py-0.5 rounded-full border border-emerald-200 dark:border-emerald-800">
            <CheckCircle2 className="h-3 w-3 text-emerald-500" />
            Clean Pass
          </span>
        );
      case 'CANCELLED_PENDING_APPROVAL':
        return (
          <span className="inline-flex items-center gap-1 text-[10px] font-semibold text-rose-700 dark:text-rose-300 bg-rose-50 dark:bg-rose-950/60 px-2 py-0.5 rounded-full border border-rose-200 dark:border-rose-800">
            <AlertTriangle className="h-3 w-3 text-rose-500" />
            Missing NCH Approval
          </span>
        );
      case 'AFTER_HOURS':
        return (
          <span className="inline-flex items-center gap-1 text-[10px] font-semibold text-amber-700 dark:text-amber-300 bg-amber-50 dark:bg-amber-950/60 px-2 py-0.5 rounded-full border border-amber-200 dark:border-amber-800">
            <Clock className="h-3 w-3 text-amber-500" />
            Non-Working Hours
          </span>
        );
      case 'SPLIT_RECEIPT':
        return (
          <span className="inline-flex items-center gap-1 text-[10px] font-semibold text-blue-700 dark:text-blue-300 bg-blue-50 dark:bg-blue-950/60 px-2 py-0.5 rounded-full border border-blue-200 dark:border-blue-800">
            <ShieldAlert className="h-3 w-3 text-blue-500" />
            Split Receipt (≤50K)
          </span>
        );
      case 'ALLOCATION_MISMATCH':
        return (
          <span className="inline-flex items-center gap-1 text-[10px] font-semibold text-purple-700 dark:text-purple-300 bg-purple-50 dark:bg-purple-950/60 px-2 py-0.5 rounded-full border border-purple-200 dark:border-purple-800">
            <Users className="h-3 w-3 text-purple-500" />
            DPD Mismatch
          </span>
        );
      default:
        return (
          <span className="inline-flex items-center gap-1 text-[10px] font-semibold text-slate-700 dark:text-slate-300 bg-slate-100 dark:bg-slate-800 px-2 py-0.5 rounded-full">
            {obsType}
          </span>
        );
    }
  };

  return (
    <Card className="overflow-hidden flex flex-col min-h-[560px]">
      {/* Top View Selector Bar */}
      <div className="px-5 py-3 border-b border-slate-200 dark:border-slate-800 flex flex-wrap items-center justify-between gap-3 bg-slate-50/50 dark:bg-slate-800/20">
        <div className="flex items-center gap-2">
          {/* TAB 1: RECONCILED SHEET */}
          <button
            onClick={() => setActiveTab('reconciled')}
            className={`px-3 py-1.5 text-xs rounded-lg font-medium transition-all flex items-center gap-1.5 cursor-pointer ${
              activeTab === 'reconciled'
                ? 'bg-emerald-600 text-white shadow-xs font-semibold'
                : 'text-slate-600 dark:text-slate-400 hover:bg-slate-200/50 dark:hover:bg-slate-800/60'
            }`}
          >
            <CheckCircle2 className="h-3.5 w-3.5" />
            <span>Reconciled Audit Sheet</span>
            <span className={`text-[10px] px-1.5 py-0.2 rounded-full font-mono ${
              activeTab === 'reconciled' ? 'bg-emerald-700 text-white' : 'bg-slate-200 dark:bg-slate-700 text-slate-600 dark:text-slate-300'
            }`}>
              {reconciledTotal.toLocaleString()}
            </span>
          </button>

          {/* TAB 2: RAW SPREADSHEET ROWS */}
          <button
            onClick={() => setActiveTab('rows')}
            className={`px-3 py-1.5 text-xs rounded-lg font-medium transition-all flex items-center gap-1.5 ${
              activeTab === 'rows'
                ? 'bg-slate-800 text-white dark:bg-slate-200 dark:text-slate-900 shadow-xs font-semibold'
                : 'text-slate-600 dark:text-slate-400 hover:bg-slate-200/50 dark:hover:bg-slate-800/60'
            }`}
          >
            <FileSpreadsheet className="h-3.5 w-3.5" />
            <span>Raw Sheets</span>
            <span className="text-[10px] px-1.5 py-0.2 rounded-full font-mono bg-slate-200 dark:bg-slate-700 text-slate-600 dark:text-slate-300">
              {totalRawRows.toLocaleString()}
            </span>
          </button>

          {/* TAB 3: DOCUMENTS */}
          <button
            onClick={() => setActiveTab('documents')}
            className={`px-3 py-1.5 text-xs rounded-lg font-medium transition-all flex items-center gap-1.5 ${
              activeTab === 'documents'
                ? 'bg-blue-600 text-white shadow-xs font-semibold'
                : 'text-slate-600 dark:text-slate-400 hover:bg-slate-200/50 dark:hover:bg-slate-800/60'
            }`}
          >
            <Layers className="h-3.5 w-3.5" />
            <span>Documents ({documents.length})</span>
          </button>
        </div>

        {/* Action Controls per Tab */}
        {activeTab === 'reconciled' ? (
          <div className="flex items-center gap-2 w-full sm:w-auto">
            <div className="relative flex-1 sm:w-64">
              <Search className="absolute left-2.5 top-2.5 h-3.5 w-3.5 text-slate-400" />
              <input
                type="text"
                placeholder="Search Account, Receipt, Customer..."
                value={reconSearchTerm}
                onChange={(e) => {
                  setReconSearchTerm(e.target.value);
                  onSearchReconciliation(e.target.value, activeReconFilter, 0);
                }}
                className="w-full pl-8 pr-3 py-1.5 text-xs rounded-md bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 focus:outline-hidden focus:ring-1 focus:ring-emerald-500 font-sans"
              />
            </div>

            <Button
              size="sm"
              onClick={onRunReconciliation}
              disabled={isReconciling}
              className="h-8 text-xs gap-1.5 bg-emerald-600 hover:bg-emerald-700 text-white"
            >
              <Play className="h-3 w-3 fill-white" />
              <span>{isReconciling ? 'Reconciling...' : 'Re-Run'}</span>
            </Button>

            <Button
              variant="outline"
              size="sm"
              onClick={onExportExcel}
              disabled={reconciledTotal === 0}
              className="h-8 text-xs gap-1.5"
            >
              <Download className="h-3.5 w-3.5 text-emerald-600" />
              <span>Export .xlsx</span>
            </Button>
          </div>
        ) : activeTab === 'rows' ? (
          <div className="flex items-center gap-2 w-full sm:w-auto">
            <div className="relative flex-1 sm:w-72">
              <Search className="absolute left-2.5 top-2.5 h-3.5 w-3.5 text-slate-400" />
              <input
                type="text"
                placeholder="Search across all spreadsheet cells..."
                value={searchTerm}
                onChange={(e) => {
                  setSearchTerm(e.target.value);
                  onSearchRows(e.target.value, activeSheet, 0);
                }}
                className="w-full pl-8 pr-3 py-1.5 text-xs rounded-md bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 focus:outline-hidden focus:ring-1 focus:ring-emerald-500 font-sans"
              />
            </div>
          </div>
        ) : (
          <div className="flex items-center gap-2 w-full sm:w-auto">
            <div className="relative flex-1 sm:w-64">
              <Search className="absolute left-2.5 top-2.5 h-3.5 w-3.5 text-slate-400" />
              <input
                type="text"
                placeholder="Search documents by name..."
                value={docSearch}
                onChange={(e) => setDocSearch(e.target.value)}
                className="w-full pl-8 pr-3 py-1.5 text-xs rounded-md bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 focus:outline-hidden focus:ring-1 focus:ring-blue-500 font-sans"
              />
            </div>

            <select
              value={docTypeFilter}
              onChange={(e) => setDocTypeFilter(e.target.value)}
              className="text-xs py-1.5 px-2 rounded-md bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 text-slate-700 dark:text-slate-300"
            >
              <option value="ALL">All Types</option>
              <option value="PDF">PDF</option>
              <option value="EMAIL">Email (.msg/.eml)</option>
              <option value="EXCEL">Spreadsheet</option>
              <option value="IMAGE">Scans / Images</option>
            </select>
          </div>
        )}
      </div>

      {/* Month / Sheet Selector (when multiple sheets exist in reconciliation) */}
      {activeTab === 'reconciled' && reconciliationSummary?.sheets && reconciliationSummary.sheets.length > 1 && (
        <div className="px-5 py-2 border-b border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-900/60 flex items-center gap-2 overflow-x-auto text-xs">
          <span className="text-[11px] font-semibold text-slate-500 uppercase tracking-wider shrink-0 flex items-center gap-1">
            <Calendar className="h-3.5 w-3.5 text-slate-400" /> Quarterly Month:
          </span>

          <button
            onClick={() => onSearchReconciliation(reconSearchTerm, activeReconFilter, 0, 'ALL')}
            className={`px-2.5 py-1 rounded-md font-medium text-xs transition-colors cursor-pointer ${
              reconSheet === 'ALL'
                ? 'bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900 font-semibold shadow-xs'
                : 'text-slate-600 dark:text-slate-400 hover:bg-slate-200/60 dark:hover:bg-slate-800'
            }`}
          >
            All Months ({reconciliationSummary.total_records})
          </button>

          {reconciliationSummary.sheets.map((sname) => {
            const sheetStats = reconciliationSummary.sheets_breakdown?.[sname];
            const isSelected = reconSheet === sname;
            return (
              <button
                key={sname}
                onClick={() => onSearchReconciliation(reconSearchTerm, activeReconFilter, 0, sname)}
                className={`px-2.5 py-1 rounded-md font-medium text-xs transition-colors cursor-pointer flex items-center gap-1.5 ${
                  isSelected
                    ? 'bg-blue-600 text-white font-semibold shadow-xs'
                    : 'text-slate-600 dark:text-slate-400 hover:bg-slate-200/60 dark:hover:bg-slate-800'
                }`}
              >
                <span>{sname}</span>
                {sheetStats && (
                  <span className={`text-[10px] px-1.5 py-0.2 rounded-full font-mono ${
                    isSelected ? 'bg-blue-700 text-white' : 'bg-slate-200 dark:bg-slate-800 text-slate-600 dark:text-slate-400'
                  }`}>
                    {sheetStats.total}
                  </span>
                )}
              </button>
            );
          })}
        </div>
      )}

      {/* Observation Filter Chips (when on Reconciled Tab) */}
      {activeTab === 'reconciled' && reconciliationSummary && (
        <div className="px-5 py-2 border-b border-slate-200/50 dark:border-slate-800 bg-slate-100/40 dark:bg-slate-900/40 flex items-center gap-2 overflow-x-auto text-xs">
          <span className="text-[11px] font-semibold text-slate-500 uppercase tracking-wider shrink-0 flex items-center gap-1">
            <Filter className="h-3 w-3" /> Filter:
          </span>

          <button
            onClick={() => {
              setActiveReconFilter('ALL');
              onSearchReconciliation(reconSearchTerm, 'ALL', 0);
            }}
            className={`px-2.5 py-1 rounded-md font-medium shrink-0 transition-colors ${
              activeReconFilter === 'ALL'
                ? 'bg-slate-800 text-white dark:bg-slate-200 dark:text-slate-900'
                : 'text-slate-600 dark:text-slate-400 hover:bg-slate-200/60 dark:hover:bg-slate-800'
            }`}
          >
            All ({reconciliationSummary.total_records})
          </button>

          <button
            onClick={() => {
              setActiveReconFilter('OBSERVATIONS');
              onSearchReconciliation(reconSearchTerm, 'OBSERVATIONS', 0);
            }}
            className={`px-2.5 py-1 rounded-md font-medium shrink-0 transition-colors flex items-center gap-1 ${
              activeReconFilter === 'OBSERVATIONS'
                ? 'bg-amber-600 text-white'
                : 'text-amber-700 dark:text-amber-400 hover:bg-amber-100 dark:hover:bg-amber-950/40'
            }`}
          >
            <AlertTriangle className="h-3 w-3" />
            <span>Observations Only ({reconciliationSummary.total_observations})</span>
          </button>

          <button
            onClick={() => {
              setActiveReconFilter('CLEAN');
              onSearchReconciliation(reconSearchTerm, 'CLEAN', 0);
            }}
            className={`px-2.5 py-1 rounded-md font-medium shrink-0 transition-colors flex items-center gap-1 ${
              activeReconFilter === 'CLEAN'
                ? 'bg-emerald-600 text-white'
                : 'text-emerald-700 dark:text-emerald-400 hover:bg-emerald-100 dark:hover:bg-emerald-950/40'
            }`}
          >
            <CheckCircle2 className="h-3 w-3" />
            <span>Clean Passes ({reconciliationSummary.clean_passes})</span>
          </button>

          <button
            onClick={() => {
              setActiveReconFilter('AFTER_HOURS');
              onSearchReconciliation(reconSearchTerm, 'AFTER_HOURS', 0);
            }}
            className={`px-2.5 py-1 rounded-md font-medium shrink-0 transition-colors ${
              activeReconFilter === 'AFTER_HOURS' ? 'bg-amber-600 text-white' : 'text-slate-600 dark:text-slate-400'
            }`}
          >
            Non-Working Hours ({reconciliationSummary.breakdown?.AFTER_HOURS || 0})
          </button>

          <button
            onClick={() => {
              setActiveReconFilter('SPLIT_RECEIPT');
              onSearchReconciliation(reconSearchTerm, 'SPLIT_RECEIPT', 0);
            }}
            className={`px-2.5 py-1 rounded-md font-medium shrink-0 transition-colors ${
              activeReconFilter === 'SPLIT_RECEIPT' ? 'bg-blue-600 text-white' : 'text-slate-600 dark:text-slate-400'
            }`}
          >
            Split Receipts ({reconciliationSummary.breakdown?.SPLIT_RECEIPT || 0})
          </button>

          <button
            onClick={() => {
              setActiveReconFilter('ALLOCATION_MISMATCH');
              onSearchReconciliation(reconSearchTerm, 'ALLOCATION_MISMATCH', 0);
            }}
            className={`px-2.5 py-1 rounded-md font-medium shrink-0 transition-colors ${
              activeReconFilter === 'ALLOCATION_MISMATCH' ? 'bg-purple-600 text-white' : 'text-slate-600 dark:text-slate-400'
            }`}
          >
            Allocation Mismatch ({reconciliationSummary.breakdown?.ALLOCATION_MISMATCH || 0})
          </button>
        </div>
      )}

      {/* Sheet Pills Subheader (when on Raw Sheets Tab) */}
      {activeTab === 'rows' && rowsResponse?.sheets && rowsResponse.sheets.length > 0 && (
        <div className="px-5 py-2 border-b border-slate-200/50 dark:border-slate-800 bg-slate-100/40 dark:bg-slate-900/40 flex items-center gap-2 overflow-x-auto text-xs">
          <span className="text-[11px] font-semibold text-slate-500 uppercase tracking-wider shrink-0 flex items-center gap-1">
            <Filter className="h-3 w-3" /> Sheets:
          </span>

          <button
            onClick={() => {
              setActiveSheet('ALL');
              onSearchRows(searchTerm, 'ALL', 0);
            }}
            className={`px-2.5 py-1 rounded font-medium shrink-0 transition-colors ${
              activeSheet === 'ALL'
                ? 'bg-slate-800 text-white dark:bg-slate-200 dark:text-slate-900'
                : 'text-slate-600 dark:text-slate-400 hover:bg-slate-200/60 dark:hover:bg-slate-800'
            }`}
          >
            All Sheets ({totalRawRows.toLocaleString()})
          </button>

          {rowsResponse.sheets.map((s) => (
            <button
              key={s.sheet_name}
              onClick={() => {
                setActiveSheet(s.sheet_name);
                onSearchRows(searchTerm, s.sheet_name, 0);
              }}
              className={`px-2.5 py-1 rounded font-medium shrink-0 transition-colors flex items-center gap-1.5 ${
                activeSheet === s.sheet_name
                  ? 'bg-emerald-600 text-white'
                  : 'text-slate-600 dark:text-slate-400 hover:bg-slate-200/60 dark:hover:bg-slate-800'
              }`}
            >
              <span>{s.sheet_name}</span>
              <span className={`text-[10px] px-1 rounded font-mono ${
                activeSheet === s.sheet_name ? 'bg-emerald-700 text-white' : 'bg-slate-200 dark:bg-slate-800 text-slate-600 dark:text-slate-300'
              }`}>
                {s.count}
              </span>
            </button>
          ))}
        </div>
      )}

      {/* Main Content Area */}
      <div className="flex-1 overflow-x-auto min-h-[380px]">
        {/* TAB 1: RECONCILED SHEET */}
        {activeTab === 'reconciled' ? (
          reconciledRows.length === 0 ? (
            <div className="py-24 text-center text-slate-400 text-xs">
              <FileSpreadsheet className="h-8 w-8 mx-auto mb-2 text-slate-300 dark:text-slate-700" />
              <p className="font-semibold text-slate-700 dark:text-slate-300">No Reconciled Rows</p>
              <p className="text-[11px] text-slate-500 mt-1 max-w-sm mx-auto">
                Click "Run Reconciliation" above to apply your template's rules to this batch.
              </p>
              <Button
                size="sm"
                onClick={onRunReconciliation}
                disabled={isReconciling}
                className="mt-3 h-8 text-xs bg-emerald-600 hover:bg-emerald-700 text-white"
              >
                Run Reconciliation Now
              </Button>
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead className="w-28 font-mono text-[11px]">Audit Status</TableHead>
                  <TableHead className="w-32 font-mono text-[11px]">Receipt No</TableHead>
                  <TableHead className="w-36 font-mono text-[11px]">Account No</TableHead>
                  <TableHead className="w-44 font-mono text-[11px]">Customer Name</TableHead>
                  <TableHead className="w-24 font-mono text-[11px] text-right">Amount (₹)</TableHead>
                  
                  {/* The 5 Validated Columns */}
                  <TableHead className="w-28 font-mono text-[11px] bg-emerald-500/10 text-emerald-800 dark:text-emerald-300 border-l border-emerald-500/20">
                    Actual Deposit
                  </TableHead>
                  <TableHead className="w-28 font-mono text-[11px] bg-emerald-500/10 text-emerald-800 dark:text-emerald-300">
                    Cancelled Date
                  </TableHead>
                  <TableHead className="w-24 font-mono text-[11px] bg-emerald-500/10 text-emerald-800 dark:text-emerald-300">
                    Caps Status
                  </TableHead>
                  <TableHead className="w-32 font-mono text-[11px] bg-emerald-500/10 text-emerald-800 dark:text-emerald-300">
                    NCH Approval
                  </TableHead>
                  <TableHead className="font-mono text-[11px] bg-emerald-500/10 text-emerald-800 dark:text-emerald-300 border-r border-emerald-500/20 min-w-[280px]">
                    Auditor's Remarks
                  </TableHead>

                  <TableHead className="w-36 font-mono text-[11px]">Matched Evidence</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {reconciledRows.map((row) => (
                  <TableRow 
                    key={row.id} 
                    className={`hover:bg-slate-50/80 dark:hover:bg-slate-800/40 ${
                      row.is_observation ? 'bg-amber-50/20 dark:bg-amber-950/10' : ''
                    }`}
                  >
                    <TableCell>{getObservationBadge(row.observation_type)}</TableCell>
                    <TableCell className="font-mono text-xs font-semibold text-slate-800 dark:text-slate-200">
                      <div className="flex items-center gap-1.5">
                        <span>{row.receipt_number}</span>
                        {row.sheet_name && (
                          <Badge variant="secondary" className="text-[9px] px-1 py-0 h-4 font-normal text-slate-500 dark:text-slate-400 shrink-0">
                            {row.sheet_name}
                          </Badge>
                        )}
                      </div>
                    </TableCell>
                    <TableCell className="font-mono text-xs text-slate-600 dark:text-slate-400">
                      {row.account_number}
                    </TableCell>
                    <TableCell className="text-xs font-medium text-slate-900 dark:text-slate-100 truncate max-w-[170px]" title={row.customer_name}>
                      {row.customer_name}
                    </TableCell>
                    <TableCell className="font-mono text-xs text-right tabular-nums text-slate-800 dark:text-slate-200 font-semibold">
                      {row.amount?.toLocaleString('en-IN')}
                    </TableCell>

                    {/* Column 1: Actual Deposit Date */}
                    <TableCell className="font-mono text-xs bg-emerald-500/5 border-l border-emerald-500/15">
                      {row.actual_deposit_date || <span className="text-slate-400">—</span>}
                    </TableCell>

                    {/* Column 2: Cancellation Date */}
                    <TableCell className="font-mono text-xs bg-emerald-500/5">
                      {row.cancellation_date || <span className="text-slate-400">—</span>}
                    </TableCell>

                    {/* Column 3: Caps Status */}
                    <TableCell className="bg-emerald-500/5">
                      {row.caps_status ? (
                        <span className="font-mono text-[10px] font-bold text-emerald-600 bg-emerald-100 dark:bg-emerald-950 px-1.5 py-0.5 rounded">
                          {row.caps_status}
                        </span>
                      ) : (
                        <span className="text-slate-400">—</span>
                      )}
                    </TableCell>

                    {/* Column 4: NCH Approval */}
                    <TableCell className="text-xs bg-emerald-500/5 font-medium">
                      {row.nch_approval || <span className="text-slate-400">—</span>}
                    </TableCell>

                    {/* Column 5: Auditor's Remarks */}
                    <TableCell className="text-xs bg-emerald-500/5 border-r border-emerald-500/15 font-medium text-slate-800 dark:text-slate-200">
                      <span className={row.is_observation ? 'text-amber-700 dark:text-amber-300 font-semibold' : 'text-slate-600 dark:text-slate-400'}>
                        {row.auditors_remarks}
                      </span>
                    </TableCell>

                    {/* Matched Evidence Docs */}
                    <TableCell>
                      {row.evidence_docs && row.evidence_docs.length > 0 ? (
                        <div className="flex flex-wrap gap-1 max-w-[180px]">
                          {row.evidence_docs.map((docName, idx) => (
                            <span 
                              key={idx} 
                              className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-blue-50 dark:bg-blue-950 text-blue-700 dark:text-blue-300 border border-blue-200/60 dark:border-blue-900 truncate max-w-[160px]"
                              title={docName}
                            >
                              {docName}
                            </span>
                          ))}
                        </div>
                      ) : (
                        <span className="text-slate-400 text-xs">—</span>
                      )}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )
        ) : activeTab === 'rows' ? (
          /* TAB 2: RAW SPREADSHEET ROWS */
          loadingRows ? (
            <div className="py-24 text-center text-slate-400 text-xs">
              Fetching spreadsheet records from SQLite...
            </div>
          ) : !rowsResponse || rowsResponse.rows.length === 0 ? (
            <div className="py-24 text-center text-slate-400 text-xs">
              No spreadsheet rows found.
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead className="w-16 font-mono text-[11px]"># Row</TableHead>
                  <TableHead className="w-44 font-mono text-[11px]">Sheet Name</TableHead>
                  <TableHead className="w-48 font-mono text-[11px]">Source File</TableHead>
                  {dynamicColumns.slice(0, 8).map((col) => (
                    <TableHead key={col} className="font-mono text-[11px] truncate max-w-[200px]" title={col}>
                      {col}
                    </TableHead>
                  ))}
                  {dynamicColumns.length > 8 && (
                    <TableHead className="font-mono text-[11px] text-slate-400">
                      +{dynamicColumns.length - 8} more cols
                    </TableHead>
                  )}
                </TableRow>
              </TableHeader>
              <TableBody>
                {rowsResponse.rows.map((row) => (
                  <TableRow key={row.id} className="hover:bg-slate-50/80 dark:hover:bg-slate-800/40">
                    <TableCell className="font-mono text-xs text-slate-400 tabular-nums">
                      {row.row_index}
                    </TableCell>
                    <TableCell>
                      <span className="font-mono text-xs font-semibold text-slate-800 dark:text-slate-200 truncate block max-w-[160px]" title={row.sheet_name}>
                        {row.sheet_name}
                      </span>
                    </TableCell>
                    <TableCell className="text-xs text-slate-500 dark:text-slate-400 truncate max-w-[180px]" title={row.file_name}>
                      {row.file_name}
                    </TableCell>
                    {dynamicColumns.slice(0, 8).map((col) => {
                      const val = row.row_data?.[col];
                      const valStr = val !== undefined && val !== null ? String(val) : '';
                      return (
                        <TableCell 
                          key={col} 
                          className="font-mono text-xs text-slate-700 dark:text-slate-300 truncate max-w-[200px]"
                          title={valStr}
                        >
                          {valStr || <span className="text-slate-300 dark:text-slate-600">—</span>}
                        </TableCell>
                      );
                    })}
                    {dynamicColumns.length > 8 && (
                      <TableCell className="text-[11px] text-slate-400 font-mono">
                        ...
                      </TableCell>
                    )}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )
        ) : (
          /* TAB 3: DOCUMENTS */
          filteredDocs.length === 0 ? (
            <div className="py-24 text-center text-slate-400 text-xs">
              No documents found.
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead className="w-16 font-mono text-[11px]">Type</TableHead>
                  <TableHead className="font-mono text-[11px]">File Name</TableHead>
                  <TableHead className="w-32 font-mono text-[11px]">Origin</TableHead>
                  <TableHead className="w-24 font-mono text-[11px]">Size</TableHead>
                  <TableHead className="w-24 font-mono text-[11px]">Extracted</TableHead>
                  <TableHead className="w-24 font-mono text-[11px]">Latency</TableHead>
                  <TableHead className="w-28 text-right font-mono text-[11px]">Transcript</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {filteredDocs.map((doc) => (
                  <TableRow key={doc.id} className="hover:bg-slate-50/80 dark:hover:bg-slate-800/40">
                    <TableCell>{getFormatBadge(doc.file_type)}</TableCell>
                    <TableCell>
                      <div className="font-medium text-xs text-slate-900 dark:text-slate-100 truncate max-w-[320px]" title={doc.file_name}>
                        {doc.file_name}
                      </div>
                      {doc.raw_text_preview && (
                        <p className="text-[11px] text-slate-400 truncate max-w-[400px] font-mono mt-0.5">
                          {doc.raw_text_preview.slice(0, 100)}...
                        </p>
                      )}
                    </TableCell>
                    <TableCell>
                      {doc.parent_file_id ? (
                        <Badge variant="secondary" className="text-[10px]">
                          Email Attachment
                        </Badge>
                      ) : (
                        <span className="text-xs text-slate-500">Direct Ingest</span>
                      )}
                    </TableCell>
                    <TableCell className="font-mono text-xs text-slate-500 tabular-nums">
                      {formatBytes(doc.file_size)}
                    </TableCell>
                    <TableCell className="font-mono text-xs tabular-nums text-slate-600 dark:text-slate-300">
                      {doc.row_count > 0 ? `${doc.row_count} rows` : '—'}
                    </TableCell>
                    <TableCell className="font-mono text-xs text-slate-500 tabular-nums">
                      {doc.processing_time_ms} ms
                    </TableCell>
                    <TableCell className="text-right">
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => onInspectDocument(doc)}
                        className="h-7 text-xs text-blue-600 dark:text-blue-400 hover:bg-blue-50 dark:hover:bg-blue-950/50"
                      >
                        <Eye className="h-3.5 w-3.5 mr-1" />
                        Inspect
                      </Button>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )
        )}
      </div>

      {/* Pagination Footer */}
      <div className="px-5 py-3 border-t border-slate-200 dark:border-slate-800 flex items-center justify-between text-xs text-slate-500 bg-slate-50/30 dark:bg-slate-900/40">
        <div className="font-mono text-[11px]">
          {activeTab === 'reconciled' ? (
            reconciledTotal > 0 ? (
              <>
                Showing records <strong className="text-slate-800 dark:text-slate-200">
                  {reconPage * pageSize + 1}
                </strong> to <strong className="text-slate-800 dark:text-slate-200">
                  {Math.min((reconPage + 1) * pageSize, reconciledTotal)}
                </strong> of <strong className="text-slate-800 dark:text-slate-200">
                  {reconciledTotal.toLocaleString()}
                </strong>
              </>
            ) : 'No reconciled records'
          ) : activeTab === 'rows' ? (
            totalRawRows > 0 ? (
              <>
                Showing records <strong className="text-slate-800 dark:text-slate-200">
                  {currentPage * pageSize + 1}
                </strong> to <strong className="text-slate-800 dark:text-slate-200">
                  {Math.min((currentPage + 1) * pageSize, totalRawRows)}
                </strong> of <strong className="text-slate-800 dark:text-slate-200">
                  {totalRawRows.toLocaleString()}
                </strong>
              </>
            ) : 'No rows'
          ) : (
            `Total Ingested Files: ${filteredDocs.length}`
          )}
        </div>

        {activeTab === 'reconciled' && reconciledTotal > 0 && (
          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              disabled={reconPage === 0}
              onClick={() => {
                const nextP = reconPage - 1;
                onReconPageChange(nextP);
                onSearchReconciliation(reconSearchTerm, activeReconFilter, nextP * pageSize);
              }}
              className="h-7 text-xs"
            >
              <ChevronLeft className="h-3.5 w-3.5 mr-1" />
              Previous
            </Button>

            <span className="font-mono text-xs px-2 text-slate-600 dark:text-slate-300">
              Page {reconPage + 1} of {reconTotalPages}
            </span>

            <Button
              variant="outline"
              size="sm"
              disabled={reconPage + 1 >= reconTotalPages}
              onClick={() => {
                const nextP = reconPage + 1;
                onReconPageChange(nextP);
                onSearchReconciliation(reconSearchTerm, activeReconFilter, nextP * pageSize);
              }}
              className="h-7 text-xs"
            >
              Next
              <ChevronRight className="h-3.5 w-3.5 ml-1" />
            </Button>
          </div>
        )}

        {activeTab === 'rows' && totalRawRows > 0 && (
          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              disabled={currentPage === 0 || loadingRows}
              onClick={() => {
                const nextP = currentPage - 1;
                onPageChange(nextP);
                onSearchRows(searchTerm, activeSheet, nextP * pageSize);
              }}
              className="h-7 text-xs"
            >
              <ChevronLeft className="h-3.5 w-3.5 mr-1" />
              Previous
            </Button>

            <span className="font-mono text-xs px-2 text-slate-600 dark:text-slate-300">
              Page {currentPage + 1} of {rawTotalPages}
            </span>

            <Button
              variant="outline"
              size="sm"
              disabled={currentPage + 1 >= rawTotalPages || loadingRows}
              onClick={() => {
                const nextP = currentPage + 1;
                onPageChange(nextP);
                onSearchRows(searchTerm, activeSheet, nextP * pageSize);
              }}
              className="h-7 text-xs"
            >
              Next
              <ChevronRight className="h-3.5 w-3.5 ml-1" />
            </Button>
          </div>
        )}
      </div>
    </Card>
  );
}
