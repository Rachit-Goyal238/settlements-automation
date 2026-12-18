import React, { useState, useEffect, useRef } from 'react';
import { 
  FileSpreadsheet, 
  Upload, 
  CheckCircle2, 
  AlertTriangle, 
  Download, 
  Play, 
  FolderOpen,
  ArrowRight
} from 'lucide-react';
import { Card, CardHeader, CardTitle, CardContent } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { toast } from 'sonner';

interface TargetFileValidatorCardProps {
  batchId: string | null;
  activeTemplateId: string;
  activeTemplateName: string;
  onValidationSuccess: (result: any) => void;
}

export function TargetFileValidatorCard({
  batchId,
  activeTemplateId,
  activeTemplateName,
  onValidationSuccess
}: TargetFileValidatorCardProps) {
  const [mode, setMode] = useState<'upload' | 'batch_file'>('batch_file');
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [batchExcelFiles, setBatchExcelFiles] = useState<Array<{ file_name: string; relative_path: string; file_size: number }>>([]);
  const [selectedBatchFileName, setSelectedBatchFileName] = useState<string>('');
  const [isValidating, setIsValidating] = useState(false);
  const [validationResult, setValidationResult] = useState<any | null>(null);

  const fileInputRef = useRef<HTMLInputElement>(null);

  // Load available Excel files in batch
  useEffect(() => {
    if (!batchId) {
      setBatchExcelFiles([]);
      setSelectedBatchFileName('');
      return;
    }

    fetch(`/api/batches/${batchId}/excel-files`)
      .then((res) => res.json())
      .then((data) => {
        const files = data.excel_files || [];
        setBatchExcelFiles(files);
        if (files.length > 0) {
          setSelectedBatchFileName(files[0].relative_path);
        }
      })
      .catch((e) => console.warn('Could not load batch excel files', e));
  }, [batchId]);

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files[0]) {
      setSelectedFile(e.target.files[0]);
    }
  };

  const handleRunValidation = async () => {
    if (!batchId) {
      toast.error('Select an active batch first.');
      return;
    }

    if (mode === 'upload' && !selectedFile) {
      toast.error('Please select an Excel file to validate.');
      return;
    }

    if (mode === 'batch_file' && !selectedBatchFileName) {
      toast.error('Please select an Excel file from the batch.');
      return;
    }

    setIsValidating(true);
    const formData = new FormData();
    formData.append('template_id', activeTemplateId);

    if (mode === 'upload' && selectedFile) {
      formData.append('target_file', selectedFile);
    } else {
      formData.append('target_file_name', selectedBatchFileName);
    }

    try {
      const res = await fetch(`/api/batches/${batchId}/validate-target-file`, {
        method: 'POST',
        body: formData
      });

      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Validation failed');

      setValidationResult(data);
      toast.success(
        `Populated ${data.summary.total_records} rows: ${data.summary.clean_passes} Clean Passes, ${data.summary.total_observations} Observations!`
      );
      onValidationSuccess(data);
    } catch (e: any) {
      toast.error(e.message || 'Validation error');
    } finally {
      setIsValidating(false);
    }
  };

  return (
    <Card className="overflow-hidden border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 rounded-xl shadow-xs">
      <CardHeader className="px-5 py-3.5 border-b border-slate-200 dark:border-slate-800 flex flex-row items-center justify-between">
        <div className="flex items-center gap-2.5">
          <div className="h-7 w-7 rounded-lg bg-emerald-50 dark:bg-emerald-950/50 text-emerald-600 dark:text-emerald-400 border border-emerald-200/60 dark:border-emerald-800/40 flex items-center justify-center">
            <FileSpreadsheet className="h-4 w-4" />
          </div>
          <div>
            <CardTitle className="text-xs font-semibold text-slate-900 dark:text-slate-100 flex items-center gap-2">
              <span>Target File Validator & Populator</span>
              <Badge variant="secondary" className="text-[10px] font-mono font-normal">
                Template: {activeTemplateName}
              </Badge>
            </CardTitle>
            <p className="text-[11px] text-slate-500 dark:text-slate-400">
              Select or upload the quarterly Excel file to fill the 5 audit columns against batch evidence.
            </p>
          </div>
        </div>

        {/* Source Mode Toggle */}
        <div className="flex items-center gap-1 bg-slate-100 dark:bg-slate-800 p-0.5 rounded-lg border border-slate-200 dark:border-slate-700 text-xs">
          <button
            onClick={() => setMode('batch_file')}
            className={`px-2.5 py-1 rounded-md transition-colors font-medium cursor-pointer ${
              mode === 'batch_file'
                ? 'bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 shadow-xs'
                : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200'
            }`}
          >
            Select from Batch
          </button>
          <button
            onClick={() => setMode('upload')}
            className={`px-2.5 py-1 rounded-md transition-colors font-medium cursor-pointer ${
              mode === 'upload'
                ? 'bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 shadow-xs'
                : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200'
            }`}
          >
            Upload Custom File
          </button>
        </div>
      </CardHeader>

      <CardContent className="p-5 space-y-4">
        {mode === 'batch_file' ? (
          <div>
            <label className="text-[11px] font-semibold text-slate-500 uppercase tracking-wider block mb-1.5">
              Choose Target Workbook in Batch
            </label>
            {batchExcelFiles.length > 0 ? (
              <select
                value={selectedBatchFileName}
                onChange={(e) => setSelectedBatchFileName(e.target.value)}
                className="w-full text-xs font-medium px-3 py-2 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-1 focus:ring-slate-400 cursor-pointer"
              >
                {batchExcelFiles.map((f) => (
                  <option key={f.relative_path} value={f.relative_path}>
                    {f.file_name} ({(f.file_size / 1024).toFixed(0)} KB)
                  </option>
                ))}
              </select>
            ) : (
              <p className="text-xs text-slate-400 italic">
                No Excel workbooks found in this batch. Switch to "Upload Custom File" above.
              </p>
            )}
          </div>
        ) : (
          <div>
            <label className="text-[11px] font-semibold text-slate-500 uppercase tracking-wider block mb-1.5">
              Upload External Excel Workbook (.xlsx)
            </label>
            <input
              ref={fileInputRef}
              type="file"
              accept=".xlsx,.xls,.csv"
              onChange={handleFileChange}
              className="hidden"
            />
            <div 
              onClick={() => fileInputRef.current?.click()}
              className="border border-dashed border-slate-300 dark:border-slate-700 hover:border-slate-400 dark:hover:border-slate-500 rounded-lg p-4 text-center cursor-pointer transition-colors bg-slate-50/50 dark:bg-slate-800/20"
            >
              <Upload className="h-5 w-5 mx-auto mb-1 text-slate-400" />
              <p className="text-xs font-medium text-slate-700 dark:text-slate-300">
                {selectedFile ? selectedFile.name : 'Click to select or drop target workbook (.xlsx)'}
              </p>
              <p className="text-[10px] text-slate-400 mt-0.5">
                The file whose rows will be validated and populated with the 5 audit columns
              </p>
            </div>
          </div>
        )}

        {/* Action Row */}
        <div className="flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-3 pt-2 border-t border-slate-200 dark:border-slate-800">
          <div className="text-xs text-slate-500 flex items-center gap-1.5">
            <span className="font-semibold text-slate-700 dark:text-slate-300">Target Action:</span>
            <span>Appends & populates: Actual Deposit, Cancelled Date, Caps Status, NCH Approval, Remarks</span>
          </div>

          <div className="flex items-center gap-2">
            <Button
              size="sm"
              onClick={handleRunValidation}
              disabled={isValidating || !batchId}
              className="h-8 text-xs gap-1.5 bg-emerald-600 hover:bg-emerald-700 text-white font-medium"
            >
              <Play className="h-3 w-3 fill-white" />
              <span>{isValidating ? 'Validating Workbook...' : 'Validate & Populate File'}</span>
            </Button>

            {validationResult && validationResult.download_url && (
              <a
                href={validationResult.download_url}
                download
                className="inline-flex items-center gap-1.5 h-8 px-3 rounded-lg text-xs font-medium bg-blue-600 hover:bg-blue-700 text-white transition-colors"
              >
                <Download className="h-3.5 w-3.5" />
                <span>Download Populated Excel</span>
              </a>
            )}
          </div>
        </div>

        {/* Live Result Summary */}
        {validationResult && (
          <div className="p-3.5 rounded-lg bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-700 flex flex-col gap-2.5 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <CheckCircle2 className="h-4 w-4 text-emerald-600 dark:text-emerald-400 shrink-0" />
                <div>
                  <span className="font-semibold text-slate-900 dark:text-slate-100">
                    Workbook Populated: {validationResult.output_file_name}
                  </span>
                  <p className="text-[11px] text-slate-500 dark:text-slate-400">
                    {validationResult.sheets_processed && validationResult.sheets_processed.length > 1
                      ? `All ${validationResult.sheets_processed.length} Quarterly Sheets Validated • Total Records: `
                      : `Target Sheet: ${validationResult.sheet_name} • Total Records: `}
                    <strong className="font-mono text-slate-700 dark:text-slate-300">{validationResult.summary.total_records}</strong>
                  </p>
                </div>
              </div>

              <div className="flex items-center gap-3">
                <span className="text-[11px] text-slate-600 dark:text-slate-300 font-mono">
                  Clean Passes: <strong className="text-emerald-600 font-semibold">{validationResult.summary.clean_passes}</strong>
                </span>
                <span className="text-[11px] text-slate-600 dark:text-slate-300 font-mono">
                  Observations: <strong className="text-amber-600 font-semibold">{validationResult.summary.total_observations}</strong>
                </span>
              </div>
            </div>

            {/* Multi-sheet breakdown pills */}
            {validationResult.summary?.sheets_breakdown && Object.keys(validationResult.summary.sheets_breakdown).length > 1 && (
              <div className="pt-2 border-t border-slate-200 dark:border-slate-700/80 flex flex-wrap items-center gap-2">
                <span className="text-[10px] font-semibold text-slate-500 uppercase tracking-wider shrink-0">
                  Quarterly Sheets:
                </span>
                {Object.entries(validationResult.summary.sheets_breakdown).map(([sname, sinfo]: [string, any]) => (
                  <span key={sname} className="px-2 py-0.5 rounded-md bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 font-mono text-[11px] text-slate-700 dark:text-slate-300">
                    <strong className="text-slate-900 dark:text-slate-100">{sname}:</strong> {sinfo.total ?? sinfo.total_records ?? 0} records ({sinfo.clean ?? sinfo.clean_passes ?? 0} clean, {sinfo.observations ?? sinfo.total_observations ?? 0} obs)
                  </span>
                ))}
              </div>
            )}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
