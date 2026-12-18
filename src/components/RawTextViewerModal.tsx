import React, { useState, useEffect } from 'react';
import { X, Copy, Check, FileText, Code, Clock, HardDrive, Layers } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { DocumentRecord } from '@/types';
import { formatBytes } from '@/lib/utils';
import { toast } from 'sonner';

interface RawTextViewerModalProps {
  document: DocumentRecord | null;
  onClose: () => void;
}

export function RawTextViewerModal({ document, onClose }: RawTextViewerModalProps) {
  const [activeTab, setActiveTab] = useState<'text' | 'metadata'>('text');
  const [fullText, setFullText] = useState<string>('');
  const [loading, setLoading] = useState(false);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!document) return;
    setLoading(true);
    fetch(`/api/documents/${document.id}`)
      .then((res) => res.json())
      .then((data) => {
        setFullText(data.document?.full_raw_text || document.raw_text_preview || '');
      })
      .catch((err) => {
        console.error(err);
        setFullText(document.raw_text_preview || 'Failed to load text transcript.');
      })
      .finally(() => setLoading(false));
  }, [document]);

  if (!document) return null;

  const handleCopy = () => {
    const content = activeTab === 'text' ? fullText : JSON.stringify(document.metadata, null, 2);
    navigator.clipboard.writeText(content);
    setCopied(true);
    toast.success('Copied to clipboard');
    setTimeout(() => setCopied(false), 1500);
  };

  return (
    <div 
      className="fixed inset-0 z-50 bg-slate-950/50 backdrop-blur-sm flex items-center justify-center p-4 sm:p-6 animate-in fade-in duration-150"
      onClick={onClose}
    >
      <div 
        className="w-full max-w-4xl rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 shadow-2xl flex flex-col max-h-[85vh] overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="px-5 py-3.5 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between bg-slate-50/50 dark:bg-slate-800/40">
          <div className="flex items-center gap-2.5 truncate mr-3">
            <span className="font-mono text-[10px] font-semibold px-1.5 py-0.5 rounded bg-slate-200/70 dark:bg-slate-800 text-slate-700 dark:text-slate-300 uppercase">
              {document.file_type}
            </span>
            <h3 className="text-xs font-semibold text-slate-900 dark:text-slate-100 truncate">
              {document.file_name}
            </h3>
          </div>

          <div className="flex items-center gap-1.5">
            <Button
              variant="outline"
              size="sm"
              onClick={handleCopy}
              className="h-7 text-xs"
            >
              {copied ? <Check className="h-3 w-3 text-emerald-500 mr-1" /> : <Copy className="h-3 w-3 mr-1" />}
              <span>{copied ? 'Copied' : 'Copy'}</span>
            </Button>
            <Button
              variant="ghost"
              size="icon"
              onClick={onClose}
              className="h-7 w-7 text-slate-400 hover:text-slate-700 dark:hover:text-slate-200"
            >
              <X className="h-4 w-4" />
            </Button>
          </div>
        </div>

        {/* Info Ribbon */}
        <div className="px-5 py-2.5 bg-slate-100/50 dark:bg-slate-800/20 border-b border-slate-200/50 dark:border-slate-800 flex items-center gap-6 text-xs text-slate-600 dark:text-slate-400">
          <div className="flex items-center gap-1.5">
            <HardDrive className="h-3.5 w-3.5 text-slate-400" />
            <span>Size: <strong className="text-slate-800 dark:text-slate-200 font-mono">{formatBytes(document.file_size)}</strong></span>
          </div>
          <div className="flex items-center gap-1.5">
            <Clock className="h-3.5 w-3.5 text-slate-400" />
            <span>Read Latency: <strong className="text-slate-800 dark:text-slate-200 font-mono">{document.processing_time_ms} ms</strong></span>
          </div>
          {document.row_count > 0 && (
            <div className="flex items-center gap-1.5">
              <Layers className="h-3.5 w-3.5 text-emerald-500" />
              <span>Extracted Rows: <strong className="text-emerald-600 dark:text-emerald-400 font-mono">{document.row_count}</strong></span>
            </div>
          )}
          {document.parent_file_id && (
            <Badge variant="secondary" className="text-[10px]">
              Extracted from Email Attachment
            </Badge>
          )}
        </div>

        {/* View mode toggle */}
        <div className="px-5 py-2 bg-slate-50/30 dark:bg-slate-900/40 border-b border-slate-200/40 dark:border-slate-800 flex gap-2">
          <button
            onClick={() => setActiveTab('text')}
            className={`px-3 py-1 text-xs rounded-md font-medium transition-colors flex items-center gap-1.5 ${
              activeTab === 'text'
                ? 'bg-blue-50 text-blue-700 dark:bg-blue-950/60 dark:text-blue-300 font-semibold'
                : 'text-slate-500 hover:text-slate-800 dark:hover:text-slate-200'
            }`}
          >
            <FileText className="h-3.5 w-3.5" />
            Extracted Text Transcript
          </button>
          <button
            onClick={() => setActiveTab('metadata')}
            className={`px-3 py-1 text-xs rounded-md font-medium transition-colors flex items-center gap-1.5 ${
              activeTab === 'metadata'
                ? 'bg-blue-50 text-blue-700 dark:bg-blue-950/60 dark:text-blue-300 font-semibold'
                : 'text-slate-500 hover:text-slate-800 dark:hover:text-slate-200'
            }`}
          >
            <Code className="h-3.5 w-3.5" />
            Metadata & Technical Specs
          </button>
        </div>

        {/* Content body */}
        <div className="flex-1 overflow-y-auto p-5 font-mono text-xs text-slate-800 dark:text-slate-200 leading-relaxed bg-slate-50/20 dark:bg-slate-950/30">
          {loading ? (
            <div className="py-12 text-center text-slate-400">Loading document transcript...</div>
          ) : activeTab === 'text' ? (
            <pre className="whitespace-pre-wrap break-words select-text font-mono text-[12px] leading-relaxed">
              {fullText || '[No readable text could be extracted from this document]'}
            </pre>
          ) : (
            <pre className="whitespace-pre-wrap break-words select-text font-mono text-[11px] text-blue-600 dark:text-blue-400">
              {JSON.stringify(document.metadata, null, 2)}
            </pre>
          )}
        </div>
      </div>
    </div>
  );
}
