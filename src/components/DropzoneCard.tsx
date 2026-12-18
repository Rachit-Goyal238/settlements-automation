import React, { useState, useCallback, useRef } from 'react';
import { useDropzone } from 'react-dropzone';
import { 
  Upload, 
  FolderUp, 
  File, 
  FileText, 
  Mail, 
  FileSpreadsheet, 
  Image as ImageIcon,
  X, 
  Play, 
  ChevronDown, 
  ChevronUp 
} from 'lucide-react';
import { Card, CardHeader, CardTitle, CardContent } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { formatBytes } from '@/lib/utils';
import { toast } from 'sonner';

interface DropzoneCardProps {
  onUploadSuccess: (batchId: string) => void;
  isOpen?: boolean;
  onToggleOpen?: () => void;
}

async function traverseEntry(entry: any): Promise<File[]> {
  return new Promise((resolve) => {
    if (entry.isFile) {
      entry.file((file: File) => resolve([file]));
    } else if (entry.isDirectory) {
      const dirReader = entry.createReader();
      const collectedEntries: any[] = [];
      const readBatch = () => {
        dirReader.readEntries(async (results: any[]) => {
          if (!results.length) {
            const nestedFiles = await Promise.all(
              collectedEntries.map((e) => traverseEntry(e))
            );
            resolve(nestedFiles.flat());
          } else {
            collectedEntries.push(...results);
            readBatch();
          }
        });
      };
      readBatch();
    } else {
      resolve([]);
    }
  });
}

export function DropzoneCard({ onUploadSuccess, isOpen = true, onToggleOpen }: DropzoneCardProps) {
  const [selectedFiles, setSelectedFiles] = useState<File[]>([]);
  const [batchName, setBatchName] = useState('');
  const [isUploading, setIsUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState<string>('');
  const folderInputRef = useRef<HTMLInputElement>(null);

  const supportedExtensions = ['eml', 'msg', 'pdf', 'png', 'jpg', 'jpeg', 'webp', 'xlsx', 'xls', 'csv'];

  const filterSupported = (files: File[]) => {
    return files.filter((f) => {
      const ext = f.name.split('.').pop()?.toLowerCase();
      return ext && supportedExtensions.includes(ext);
    });
  };

  const handleCustomDrop = async (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();

    const items = e.dataTransfer.items;
    if (items && items.length > 0) {
      const promises: Promise<File[]>[] = [];
      let detectedFolderName = '';

      for (let i = 0; i < items.length; i++) {
        const item = items[i];
        if (typeof item.webkitGetAsEntry === 'function') {
          const entry = item.webkitGetAsEntry();
          if (entry) {
            if (entry.isDirectory && !detectedFolderName) {
              detectedFolderName = entry.name;
            }
            promises.push(traverseEntry(entry));
          }
        }
      }

      const fileArrays = await Promise.all(promises);
      const allFiles = filterSupported(fileArrays.flat());

      if (allFiles.length > 0) {
        setSelectedFiles((prev) => [...prev, ...allFiles]);
        if (detectedFolderName && !batchName) {
          setBatchName(detectedFolderName);
        }
        toast.info(`Added ${allFiles.length} files from dropped folder`);
      }
    }
  };

  const onDrop = useCallback((acceptedFiles: File[]) => {
    const valid = filterSupported(acceptedFiles);
    setSelectedFiles((prev) => [...prev, ...valid]);
  }, []);

  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    onDrop,
    noClick: false,
    accept: {
      'message/rfc822': ['.eml'],
      'application/vnd.ms-outlook': ['.msg'],
      'application/pdf': ['.pdf'],
      'image/png': ['.png'],
      'image/jpeg': ['.jpg', '.jpeg'],
      'image/webp': ['.webp'],
      'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet': ['.xlsx'],
      'application/vnd.ms-excel': ['.xls'],
      'text/csv': ['.csv'],
    },
  });

  const handleFolderSelect = (e: React.ChangeEvent<HTMLInputElement>) => {
    const fileList = e.target.files;
    if (!fileList || fileList.length === 0) return;

    const files = filterSupported(Array.from(fileList));
    if (files.length === 0) {
      toast.warning('No supported settlement files found in selected directory.');
      return;
    }

    const firstPath = fileList[0].webkitRelativePath;
    if (firstPath) {
      const rootFolder = firstPath.split('/')[0];
      if (rootFolder && !batchName) {
        setBatchName(rootFolder);
      }
    }

    setSelectedFiles((prev) => [...prev, ...files]);
    toast.success(`Loaded ${files.length} files from folder`);
    e.target.value = '';
  };

  const removeFile = (index: number) => {
    setSelectedFiles((prev) => prev.filter((_, i) => i !== index));
  };

  const handleStartExtraction = async () => {
    if (selectedFiles.length === 0) {
      toast.error('Select at least one file or folder to ingest.');
      return;
    }

    setIsUploading(true);
    setUploadProgress(`Processing ${selectedFiles.length} files...`);

    const formData = new FormData();
    if (batchName.trim()) {
      formData.append('batch_name', batchName.trim());
    }
    selectedFiles.forEach((file) => {
      const filename = file.webkitRelativePath || file.name;
      formData.append('files', file, filename);
    });

    try {
      const response = await fetch('/api/upload', {
        method: 'POST',
        body: formData,
      });

      if (!response.ok) {
        const errData = await response.json().catch(() => ({}));
        throw new Error(errData.error || `Upload failed with status: ${response.status}`);
      }

      const data = await response.json();
      toast.success(`Ingested ${data.total_documents} documents & ${data.total_rows} spreadsheet rows`);
      setSelectedFiles([]);
      setBatchName('');
      onUploadSuccess(data.batch_id);
    } catch (err: any) {
      console.error(err);
      toast.error(`Ingestion error: ${err.message || 'Unknown error'}`);
    } finally {
      setIsUploading(false);
      setUploadProgress('');
    }
  };

  const getFileIcon = (fileName: string) => {
    const ext = fileName.split('.').pop()?.toLowerCase();
    if (ext === 'eml' || ext === 'msg') return <Mail className="h-3.5 w-3.5 text-amber-500" />;
    if (ext === 'pdf') return <FileText className="h-3.5 w-3.5 text-rose-500" />;
    if (['png', 'jpg', 'jpeg', 'webp'].includes(ext || '')) return <ImageIcon className="h-3.5 w-3.5 text-blue-500" />;
    if (['xlsx', 'xls', 'csv'].includes(ext || '')) return <FileSpreadsheet className="h-3.5 w-3.5 text-emerald-500" />;
    return <File className="h-3.5 w-3.5 text-slate-500" />;
  };

  return (
    <Card className="overflow-hidden">
      <input
        ref={folderInputRef}
        type="file"
        // @ts-ignore
        webkitdirectory=""
        directory=""
        multiple
        className="hidden"
        onChange={handleFolderSelect}
      />

      {/* Header bar */}
      <div className="px-5 py-3 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between bg-slate-50/40 dark:bg-slate-800/20">
        <div className="flex items-center gap-2">
          <span className="text-xs font-semibold text-slate-800 dark:text-slate-200">
            Batch Intake
          </span>
          <span className="text-[11px] text-slate-400 font-normal">
            (PDF, MSG, EML, XLSX, Scans)
          </span>
        </div>

        <div className="flex items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={() => folderInputRef.current?.click()}
            className="h-7 text-[11px]"
          >
            <FolderUp className="h-3.5 w-3.5 mr-1 text-slate-500" />
            <span>Select Folder</span>
          </Button>

          {onToggleOpen && (
            <Button
              variant="ghost"
              size="icon"
              onClick={onToggleOpen}
              className="h-7 w-7 text-slate-500"
            >
              {isOpen ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
            </Button>
          )}
        </div>
      </div>

      {isOpen && (
        <CardContent className="p-4 sm:p-5 space-y-4">
          {/* Drop area */}
          <div
            {...getRootProps()}
            onDrop={handleCustomDrop}
            className={`border border-dashed rounded-xl p-5 flex flex-col items-center justify-center text-center cursor-pointer transition-colors ${
              isDragActive
                ? 'border-blue-500 bg-blue-50/40 dark:bg-blue-950/20'
                : 'border-slate-200 dark:border-slate-800 hover:border-slate-400 dark:hover:border-slate-600 bg-slate-50/20 dark:bg-slate-900/40'
            }`}
          >
            <input {...getInputProps()} />
            <Upload className="h-5 w-5 text-slate-400 mb-1.5" />
            <p className="text-xs font-medium text-slate-700 dark:text-slate-300">
              {isDragActive
                ? 'Drop settlement folder or files...'
                : 'Drag & drop a folder or multiple files here, or click to browse'}
            </p>
            <p className="text-[11px] text-slate-400 mt-0.5">
              Files are parsed 100% locally and stored into SQLite
            </p>
          </div>

          {/* Queue display if files selected */}
          {selectedFiles.length > 0 && (
            <div className="space-y-3 pt-1">
              <div className="flex items-center justify-between text-xs">
                <div className="flex items-center gap-2 font-medium text-slate-700 dark:text-slate-300">
                  <span>Queued ({selectedFiles.length})</span>
                  <span className="text-slate-400 font-mono text-[11px]">
                    {formatBytes(selectedFiles.reduce((acc, f) => acc + f.size, 0))}
                  </span>
                </div>
                <button
                  onClick={() => setSelectedFiles([])}
                  disabled={isUploading}
                  className="text-[11px] text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 cursor-pointer disabled:opacity-50"
                >
                  Clear all
                </button>
              </div>

              {/* Scrollable Chip Grid */}
              <div className="flex flex-wrap gap-1.5 max-h-32 overflow-y-auto pr-1">
                {selectedFiles.map((f, i) => (
                  <div
                    key={i}
                    className="inline-flex items-center gap-1.5 pl-2 pr-1.5 py-1 rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-800/60 text-[11px]"
                  >
                    {getFileIcon(f.name)}
                    <span className="max-w-[140px] truncate font-medium text-slate-700 dark:text-slate-300" title={f.name}>
                      {f.name}
                    </span>
                    {!isUploading && (
                      <button
                        onClick={() => removeFile(i)}
                        className="text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 p-0.5 rounded cursor-pointer"
                      >
                        <X className="h-3 w-3" />
                      </button>
                    )}
                  </div>
                ))}
              </div>

              {/* Action row */}
              <div className="flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-3 pt-2 border-t border-slate-200 dark:border-slate-800">
                <input
                  type="text"
                  placeholder="Optional Batch Identifier"
                  value={batchName}
                  onChange={(e) => setBatchName(e.target.value)}
                  className="text-xs px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 placeholder:text-slate-400 focus:outline-none focus:ring-1 focus:ring-blue-500 w-full sm:w-64"
                />

                <Button
                  onClick={handleStartExtraction}
                  disabled={isUploading}
                  className="h-8 text-xs font-medium"
                >
                  {isUploading ? (
                    <>
                      <div className="h-3 w-3 border-2 border-white/30 border-t-white rounded-full animate-spin mr-1.5" />
                      <span>{uploadProgress || 'Processing...'}</span>
                    </>
                  ) : (
                    <>
                      <Play className="h-3 w-3 fill-current mr-1.5" />
                      <span>Process & Stage Batch</span>
                    </>
                  )}
                </Button>
              </div>
            </div>
          )}
        </CardContent>
      )}
    </Card>
  );
}
