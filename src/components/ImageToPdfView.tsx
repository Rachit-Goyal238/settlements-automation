import React, { useState, useRef } from 'react';
import {
  FileImage,
  Upload,
  FileDown,
  ArrowUp,
  ArrowDown,
  Trash2,
  FolderPlus,
  Scissors,
  Archive,
  BookOpen,
  RotateCcw,
  Loader2,
  CheckCircle2,
  Image as ImageIcon,
} from 'lucide-react';
import { Card, CardHeader, CardTitle, CardContent } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { toast } from 'sonner';

interface ImgItem {
  image_id: string;
  file_name: string;
  file_size: number;
  width: number;
  height: number;
  preview_url: string;
  detected_ref: string;
  fname_base: string;
  page_no: number | null;
  detected_total_pages: number | null;
  detected_page_label: string;
  ocr_preview: string;
  serial_no: number;
}

interface PdfGroup {
  group_id: string;
  serial_no: number;
  pdf_name: string;
  match_reason: string;
  images: ImgItem[];
}

export function ImageToPdfView() {
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [groups, setGroups] = useState<PdfGroup[]>([]);
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [isExporting, setIsExporting] = useState<string | null>(null);
  const [runOcr, setRunOcr] = useState(true);
  const [dragActive, setDragActive] = useState(false);

  const fileInputRef = useRef<HTMLInputElement>(null);

  const renumberGroups = (next: PdfGroup[]): PdfGroup[] => {
    return next
      .filter((g) => g.images.length > 0)
      .map((g, gIdx) => ({
        ...g,
        serial_no: gIdx + 1,
        images: g.images.map((im, iIdx) => ({
          ...im,
          serial_no: iIdx + 1,
        })),
      }));
  };

  const handleUploadFiles = async (fileList: FileList | File[]) => {
    const files = Array.from(fileList).filter((f) =>
      /\.(png|jpe?g|bmp|tiff?|webp)$/i.test(f.name)
    );
    if (files.length === 0) {
      toast.error('Please select image files (.png, .jpg, .jpeg, .bmp, .tiff, .webp).');
      return;
    }

    setIsAnalyzing(true);
    const formData = new FormData();
    formData.append('run_ocr', String(runOcr));
    files.forEach((f) => formData.append('files', f));

    try {
      const res = await fetch('/api/img2pdf/analyze', {
        method: 'POST',
        body: formData,
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Failed to analyze images');

      setSessionId(data.session_id);
      setGroups(data.groups || []);
      toast.success(
        `Grouped ${data.total_images} image${data.total_images === 1 ? '' : 's'} into ${data.total_pdfs} PDF${data.total_pdfs === 1 ? '' : 's'}.`
      );
    } catch (e: any) {
      toast.error(e.message || 'Image grouping failed');
    } finally {
      setIsAnalyzing(false);
    }
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setDragActive(false);
    if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
      handleUploadFiles(e.dataTransfer.files);
    }
  };

  const moveImageInGroup = (groupId: string, imgIdx: number, delta: -1 | 1) => {
    setGroups((prev) =>
      renumberGroups(
        prev.map((g) => {
          if (g.group_id !== groupId) return g;
          const targetIdx = imgIdx + delta;
          if (targetIdx < 0 || targetIdx >= g.images.length) return g;
          const arr = [...g.images];
          const [moved] = arr.splice(imgIdx, 1);
          arr.splice(targetIdx, 0, moved);
          return { ...g, images: arr };
        })
      )
    );
  };

  const moveImageToGroup = (fromGroupId: string, imageId: string, toGroupId: string) => {
    if (fromGroupId === toGroupId) return;
    setGroups((prev) => {
      let movedItem: ImgItem | null = null;
      const without = prev.map((g) => {
        if (g.group_id !== fromGroupId) return g;
        const found = g.images.find((i) => i.image_id === imageId);
        if (found) movedItem = found;
        return { ...g, images: g.images.filter((i) => i.image_id !== imageId) };
      });
      if (!movedItem) return prev;
      if (toGroupId === '__NEW__') {
        const nextSerial = without.length + 1;
        return renumberGroups([
          ...without,
          {
            group_id: `grp_new_${Date.now()}`,
            serial_no: nextSerial,
            pdf_name: `PDF-${String(nextSerial).padStart(2, '0')}_${(movedItem as ImgItem).fname_base || 'group'}`,
            match_reason: 'Manual Group',
            images: [movedItem],
          },
        ]);
      }
      return renumberGroups(
        without.map((g) =>
          g.group_id === toGroupId
            ? { ...g, images: [...g.images, movedItem as ImgItem] }
            : g
        )
      );
    });
  };

  const removeImage = (groupId: string, imageId: string) => {
    setGroups((prev) =>
      renumberGroups(
        prev.map((g) =>
          g.group_id === groupId
            ? { ...g, images: g.images.filter((i) => i.image_id !== imageId) }
            : g
        )
      )
    );
  };

  const renameGroup = (groupId: string, pdfName: string) => {
    setGroups((prev) =>
      prev.map((g) => (g.group_id === groupId ? { ...g, pdf_name: pdfName } : g))
    );
  };

  const triggerDownload = async (mode: 'zip' | 'combined' | 'single', singleGroup?: PdfGroup) => {
    if (!sessionId) return;
    const key = mode === 'single' ? singleGroup?.group_id || 'single' : mode;
    setIsExporting(key);
    try {
      const payload = {
        mode,
        groups: mode === 'single' && singleGroup ? [singleGroup] : groups,
      };
      const res = await fetch(`/api/img2pdf/${sessionId}/export`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({ error: 'Export failed' }));
        throw new Error(err.error || 'Export failed');
      }
      const blob = await res.blob();
      const cd = res.headers.get('Content-Disposition') || '';
      const m = cd.match(/filename="?([^"]+)"?/i);
      const fallbackName =
        mode === 'zip'
          ? 'Grouped_PDFs.zip'
          : mode === 'combined'
          ? 'All_Grouped_Images_Combined.pdf'
          : `${singleGroup?.pdf_name || 'document'}.pdf`;
      const downloadName = m ? m[1] : fallbackName;

      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = downloadName;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      toast.success(`Downloaded ${downloadName}`);
    } catch (e: any) {
      toast.error(e.message || 'Export error');
    } finally {
      setIsExporting(null);
    }
  };

  const totalImages = groups.reduce((acc, g) => acc + g.images.length, 0);

  return (
    <div className="space-y-4">
      {/* Header Banner */}
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 bg-white dark:bg-slate-900 p-4 rounded-xl border border-slate-200 dark:border-slate-800 shadow-xs">
        <div>
          <div className="flex items-center gap-2">
            <span className="text-[10px] font-semibold uppercase tracking-wider px-2 py-0.5 rounded-md bg-blue-50 dark:bg-blue-950 text-blue-700 dark:text-blue-300 border border-blue-200 dark:border-blue-800">
              Standalone Tool
            </span>
            <span className="text-xs text-slate-400 font-mono">Image → PDF Organizer</span>
          </div>
          <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100 mt-1">
            Image to PDF Grouping & Serial Arrangement
          </h2>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Upload multiple images to automatically identify which ones belong to the same PDF, order pages by serial number, review/adjust groups, and convert to PDF.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {groups.length > 0 && (
            <>
              <Button
                variant="outline"
                size="sm"
                onClick={() => {
                  setSessionId(null);
                  setGroups([]);
                }}
                className="h-8 text-xs gap-1.5"
              >
                <RotateCcw className="h-3.5 w-3.5" />
                <span>Start Over</span>
              </Button>
              <Button
                variant="outline"
                size="sm"
                disabled={isExporting !== null}
                onClick={() => triggerDownload('combined')}
                className="h-8 text-xs gap-1.5"
              >
                <BookOpen className="h-3.5 w-3.5" />
                <span>{isExporting === 'combined' ? 'Building...' : 'Download Combined PDF'}</span>
              </Button>
              <Button
                size="sm"
                disabled={isExporting !== null}
                onClick={() => triggerDownload('zip')}
                className="h-8 text-xs gap-1.5 bg-blue-600 hover:bg-blue-700 text-white"
              >
                <Archive className="h-3.5 w-3.5" />
                <span>{isExporting === 'zip' ? 'Packing...' : `Download All PDFs (.zip)`}</span>
              </Button>
            </>
          )}
        </div>
      </div>

      {/* Upload Dropzone */}
      <Card className="p-5">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 mb-3">
          <div className="text-xs font-semibold text-slate-700 dark:text-slate-300 flex items-center gap-2">
            <FileImage className="h-4 w-4 text-blue-600" />
            <span>Upload Images (.png, .jpg, .jpeg, .bmp, .tiff, .webp)</span>
          </div>
          <label className="flex items-center gap-2 text-xs text-slate-600 dark:text-slate-400 cursor-pointer select-none">
            <input
              type="checkbox"
              checked={runOcr}
              onChange={(e) => setRunOcr(e.target.checked)}
              className="accent-blue-600"
            />
            <span>Use OCR to match Loan/Ref IDs &amp; page numbers</span>
          </label>
        </div>

        <input
          ref={fileInputRef}
          type="file"
          accept=".png,.jpg,.jpeg,.bmp,.tiff,.tif,.webp"
          multiple
          onChange={(e) => e.target.files && handleUploadFiles(e.target.files)}
          className="hidden"
        />

        <div
          onClick={() => fileInputRef.current?.click()}
          onDragOver={(e) => {
            e.preventDefault();
            setDragActive(true);
          }}
          onDragLeave={() => setDragActive(false)}
          onDrop={handleDrop}
          className={`border-2 border-dashed rounded-xl p-8 text-center cursor-pointer transition-colors ${
            dragActive
              ? 'border-blue-500 bg-blue-50/60 dark:bg-blue-950/30'
              : 'border-slate-300 dark:border-slate-700 hover:border-blue-400 bg-slate-50/50 dark:bg-slate-800/20'
          }`}
        >
          {isAnalyzing ? (
            <div className="flex flex-col items-center gap-2">
              <Loader2 className="h-7 w-7 text-blue-600 animate-spin" />
              <p className="text-xs font-medium text-slate-700 dark:text-slate-200">
                Scanning images, detecting matching documents &amp; ordering pages...
              </p>
            </div>
          ) : (
            <div className="flex flex-col items-center gap-1.5">
              <Upload className="h-6 w-6 text-slate-400" />
              <p className="text-xs font-medium text-slate-700 dark:text-slate-200">
                Click to select or drag &amp; drop multiple images here
              </p>
              <p className="text-[11px] text-slate-400">
                Automatically groups by shared Loan/Receipt/Ref ID (via OCR) or filename prefix, and orders pages by serial number (`Page 1 of 3`, `_p1`, `_02`, etc.)
              </p>
            </div>
          )}
        </div>
      </Card>

      {/* Summary Strip */}
      {groups.length > 0 && (
        <div className="flex flex-wrap items-center gap-3 px-1 text-xs text-slate-600 dark:text-slate-300">
          <span className="inline-flex items-center gap-1.5 font-medium">
            <CheckCircle2 className="h-4 w-4 text-emerald-600" />
            <span>
              <strong className="font-mono">{totalImages}</strong> images organized into{' '}
              <strong className="font-mono">{groups.length}</strong> PDF group{groups.length === 1 ? '' : 's'}
            </span>
          </span>
          <span className="text-[11px] text-slate-400">
            Review below — reorder pages with arrows, move images between PDFs, or rename any PDF before downloading.
          </span>
        </div>
      )}

      {/* Grouped PDF Cards */}
      <div className="space-y-4">
        {groups.map((grp) => (
          <Card key={grp.group_id} className="overflow-hidden">
            <CardHeader className="px-4 py-3 border-b border-slate-200 dark:border-slate-800 bg-slate-50/70 dark:bg-slate-800/40 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2 flex-1 min-w-0">
                <Badge className="bg-slate-900 dark:bg-blue-600 text-white font-mono text-[10px]">
                  PDF #{grp.serial_no}
                </Badge>
                <input
                  type="text"
                  value={grp.pdf_name}
                  onChange={(e) => renameGroup(grp.group_id, e.target.value)}
                  className="text-xs font-semibold px-2.5 py-1 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 min-w-[200px]"
                  title="Edit output PDF filename"
                />
                <Badge variant="secondary" className="text-[10px] font-normal">
                  {grp.match_reason}
                </Badge>
                <span className="text-[11px] text-slate-500 font-mono">
                  {grp.images.length} page{grp.images.length === 1 ? '' : 's'}
                </span>
              </div>

              <Button
                size="sm"
                variant="outline"
                disabled={isExporting !== null}
                onClick={() => triggerDownload('single', grp)}
                className="h-7 text-xs gap-1.5 border-blue-200 text-blue-700 hover:bg-blue-50 dark:border-blue-800 dark:text-blue-300 shrink-0"
              >
                <FileDown className="h-3.5 w-3.5" />
                <span>{isExporting === grp.group_id ? 'Converting...' : 'Download PDF'}</span>
              </Button>
            </CardHeader>

            <CardContent className="p-3 divide-y divide-slate-100 dark:divide-slate-800">
              {grp.images.map((im, idx) => (
                <div
                  key={im.image_id}
                  className="py-2.5 first:pt-1 last:pb-1 flex flex-col sm:flex-row sm:items-center gap-3"
                >
                  {/* Serial badge + thumbnail */}
                  <div className="flex items-center gap-3 min-w-0 flex-1">
                    <span className="h-7 w-7 rounded-md bg-blue-50 dark:bg-blue-950/60 border border-blue-200 dark:border-blue-800 text-blue-700 dark:text-blue-300 font-mono text-xs font-semibold flex items-center justify-center shrink-0">
                      {im.serial_no}
                    </span>

                    <div className="h-14 w-14 rounded-md overflow-hidden border border-slate-200 dark:border-slate-700 bg-slate-100 dark:bg-slate-800 shrink-0 flex items-center justify-center">
                      <img
                        src={im.preview_url}
                        alt={im.file_name}
                        className="h-full w-full object-cover"
                      />
                    </div>

                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="text-xs font-medium text-slate-900 dark:text-slate-100 truncate">
                          {im.file_name}
                        </span>
                        {im.detected_page_label && (
                          <Badge variant="outline" className="text-[10px] py-0 h-4">
                            {im.detected_page_label}
                          </Badge>
                        )}
                        {im.detected_ref && (
                          <Badge variant="secondary" className="text-[10px] font-mono py-0 h-4">
                            Ref: {im.detected_ref}
                          </Badge>
                        )}
                      </div>
                      <p className="text-[11px] text-slate-400 truncate mt-0.5">
                        {im.ocr_preview || `${im.width}×${im.height}px • ${(im.file_size / 1024).toFixed(0)} KB`}
                      </p>
                    </div>
                  </div>

                  {/* Controls */}
                  <div className="flex flex-wrap items-center gap-1.5 shrink-0">
                    <Button
                      variant="ghost"
                      size="icon"
                      onClick={() => moveImageInGroup(grp.group_id, idx, -1)}
                      disabled={idx === 0}
                      className="h-7 w-7"
                      title="Move page up"
                    >
                      <ArrowUp className="h-3.5 w-3.5" />
                    </Button>
                    <Button
                      variant="ghost"
                      size="icon"
                      onClick={() => moveImageInGroup(grp.group_id, idx, 1)}
                      disabled={idx === grp.images.length - 1}
                      className="h-7 w-7"
                      title="Move page down"
                    >
                      <ArrowDown className="h-3.5 w-3.5" />
                    </Button>

                    <select
                      value={grp.group_id}
                      onChange={(e) => moveImageToGroup(grp.group_id, im.image_id, e.target.value)}
                      className="text-[11px] px-2 py-1 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-700 dark:text-slate-200 max-w-[160px]"
                      title="Move image to another PDF group"
                    >
                      {groups.map((targetG) => (
                        <option key={targetG.group_id} value={targetG.group_id}>
                          PDF #{targetG.serial_no}: {targetG.pdf_name.slice(0, 18)}
                        </option>
                      ))}
                      <option value="__NEW__">+ Split to New PDF</option>
                    </select>

                    <Button
                      variant="ghost"
                      size="icon"
                      onClick={() => removeImage(grp.group_id, im.image_id)}
                      className="h-7 w-7 text-slate-400 hover:text-rose-600"
                      title="Remove image"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </Button>
                  </div>
                </div>
              ))}
            </CardContent>
          </Card>
        ))}
      </div>
    </div>
  );
}
