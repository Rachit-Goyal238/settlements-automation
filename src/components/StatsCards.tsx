import React from 'react';
import { Card, CardHeader, CardTitle, CardContent } from '@/components/ui/card';
import { FileStack, Table2, Layers, HardDrive } from 'lucide-react';
import { DocumentRecord, BatchRowsResponse } from '@/types';
import { formatBytes } from '@/lib/utils';

interface StatsCardsProps {
  documents: DocumentRecord[];
  rowsResponse: BatchRowsResponse | null;
  totalRows?: number;
}

export function StatsCards({ documents, rowsResponse, totalRows }: StatsCardsProps) {
  const docCount = documents.length;
  const rowCount = totalRows ?? rowsResponse?.total ?? 0;
  const sheetsCount = rowsResponse?.sheets?.length ?? 0;
  const totalBytes = documents.reduce((acc, d) => acc + (d.file_size || 0), 0);

  const pdfCount = documents.filter((d) => d.file_type.toLowerCase() === 'pdf').length;
  const emailCount = documents.filter((d) => ['eml', 'msg'].includes(d.file_type.toLowerCase())).length;
  const excelCount = documents.filter((d) => ['xlsx', 'xls', 'csv'].includes(d.file_type.toLowerCase())).length;
  const scanCount = documents.filter((d) => ['png', 'jpg', 'jpeg', 'webp'].includes(d.file_type.toLowerCase())).length;

  return (
    <div className="grid grid-cols-2 lg:grid-cols-4 gap-3.5">
      <Card>
        <CardHeader className="flex flex-row items-center justify-between pb-1.5 space-y-0 p-4">
          <CardTitle className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
            Ingested Documents
          </CardTitle>
          <FileStack className="w-4 h-4 text-slate-400" />
        </CardHeader>
        <CardContent className="p-4 pt-0">
          <div className="text-2xl font-bold tracking-tight text-slate-900 dark:text-slate-100 tabular-nums">
            {docCount}
          </div>
          <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
            {formatBytes(totalBytes)} • {pdfCount} PDF, {emailCount} MSG, {scanCount} Img, {excelCount} Sheets
          </p>
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="flex flex-row items-center justify-between pb-1.5 space-y-0 p-4">
          <CardTitle className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
            Spreadsheet Rows
          </CardTitle>
          <Table2 className="w-4 h-4 text-emerald-500" />
        </CardHeader>
        <CardContent className="p-4 pt-0">
          <div className="text-2xl font-bold tracking-tight text-emerald-600 dark:text-emerald-400 tabular-nums">
            {rowCount.toLocaleString()}
          </div>
          <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
            100% of Excel & CSV records staged
          </p>
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="flex flex-row items-center justify-between pb-1.5 space-y-0 p-4">
          <CardTitle className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
            Indexed Sheets
          </CardTitle>
          <Layers className="w-4 h-4 text-blue-500" />
        </CardHeader>
        <CardContent className="p-4 pt-0">
          <div className="text-2xl font-bold tracking-tight text-blue-600 dark:text-blue-400 tabular-nums">
            {sheetsCount}
          </div>
          <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
            Multi-sheet workbooks preserved
          </p>
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="flex flex-row items-center justify-between pb-1.5 space-y-0 p-4">
          <CardTitle className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
            Local Storage
          </CardTitle>
          <HardDrive className="w-4 h-4 text-slate-400" />
        </CardHeader>
        <CardContent className="p-4 pt-0">
          <div className="text-2xl font-bold tracking-tight text-slate-900 dark:text-slate-100 tabular-nums">
            SQLite <span className="text-xs font-normal text-emerald-600 dark:text-emerald-400 font-mono">WAL</span>
          </div>
          <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
            100% local, offline & air-gapped
          </p>
        </CardContent>
      </Card>
    </div>
  );
}
