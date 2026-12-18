import React from 'react';
import { History, Calendar, FileStack, ArrowRight, Trash2 } from 'lucide-react';
import { Card, CardHeader, CardTitle, CardContent } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { BatchSummary } from '@/types';
import { toast } from 'sonner';

interface BatchHistoryViewProps {
  batches: BatchSummary[];
  onSelectBatch: (batchId: string) => void;
  onRefresh: () => void;
}

export function BatchHistoryView({ batches, onSelectBatch, onRefresh }: BatchHistoryViewProps) {
  const handleDeleteBatch = async (batchId: string, e: React.MouseEvent) => {
    e.stopPropagation();
    if (!confirm('Delete this batch and its staged records from SQLite?')) return;

    try {
      const res = await fetch(`/api/batches/${batchId}`, { method: 'DELETE' });
      if (!res.ok) throw new Error('Failed to delete batch');
      toast.success('Batch removed');
      onRefresh();
    } catch (err: any) {
      toast.error(err.message || 'Error deleting batch');
    }
  };

  return (
    <Card>
      <CardHeader className="p-5 border-b border-slate-200 dark:border-slate-800">
        <div className="flex items-center justify-between">
          <div>
            <CardTitle>Batch Archive</CardTitle>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
              Historical batches persisted in local SQLite. Select any batch to inspect.
            </p>
          </div>
          <Badge variant="secondary" className="font-mono text-xs">
            {batches.length} {batches.length === 1 ? 'batch' : 'batches'}
          </Badge>
        </div>
      </CardHeader>

      <CardContent className="p-0">
        {batches.length === 0 ? (
          <div className="py-16 text-center text-slate-400">
            <History className="h-6 w-6 mx-auto mb-2 opacity-30" />
            <p className="text-xs">No batches ingested yet.</p>
          </div>
        ) : (
          <div className="divide-y divide-slate-200/60 dark:divide-white/5">
            {batches.map((b) => (
              <div
                key={b.id}
                onClick={() => onSelectBatch(b.id)}
                className="p-4 hover:bg-slate-50/70 dark:hover:bg-slate-800/40 transition-colors cursor-pointer flex items-center justify-between gap-4 group"
              >
                <div className="truncate flex-1">
                  <div className="flex items-center gap-2">
                    <h4 className="text-xs font-semibold text-slate-900 dark:text-slate-100 group-hover:text-blue-600 transition-colors truncate">
                      {b.name}
                    </h4>
                    <Badge variant={b.status === 'COMPLETED' ? 'success' : 'secondary'} className="text-[10px]">
                      {b.status}
                    </Badge>
                  </div>
                  <p className="text-[11px] text-slate-400 font-mono mt-1">
                    ID: {b.id.slice(0, 8)} • Ingested on {new Date(b.created_at).toLocaleString()}
                  </p>
                </div>

                <div className="flex items-center gap-3 shrink-0">
                  <span className="text-xs font-mono font-medium text-slate-700 dark:text-slate-300">
                    {b.total_documents || 0} docs • {b.total_rows || 0} rows
                  </span>

                  <Button
                    variant="ghost"
                    size="icon"
                    onClick={(e) => handleDeleteBatch(b.id, e)}
                    className="h-8 w-8 text-slate-400 hover:text-rose-600"
                    title="Delete batch"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </Button>

                  <ArrowRight className="h-4 w-4 text-slate-300 group-hover:text-blue-600 group-hover:translate-x-0.5 transition-all" />
                </div>
              </div>
            ))}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
