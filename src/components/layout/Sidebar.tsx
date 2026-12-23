import React from 'react';
import { 
  Layers, 
  History, 
  FileSpreadsheet, 
  FileImage,
  Settings, 
  Shield, 
  Database,
  FolderOpen,
  CheckCircle2
} from 'lucide-react';
import { cn } from '@/lib/utils';

export type NavItem = 'workbench' | 'img2pdf' | 'history' | 'templates' | 'settings';

interface SidebarProps {
  currentTab: NavItem;
  onSelectTab: (tab: NavItem) => void;
  batchCount: number;
  totalRecords: number;
}

export function Sidebar({ currentTab, onSelectTab, batchCount, totalRecords }: SidebarProps) {
  const navItems = [
    {
      id: 'workbench' as NavItem,
      label: 'Reconciliation Workbench',
      icon: Layers,
      count: totalRecords > 0 ? totalRecords : undefined,
    },
    {
      id: 'img2pdf' as NavItem,
      label: 'Image to PDF',
      icon: FileImage,
    },
    {
      id: 'history' as NavItem,
      label: 'Batch History',
      icon: History,
      count: batchCount > 0 ? batchCount : undefined,
    },
    {
      id: 'templates' as NavItem,
      label: 'Excel Mapping Rules',
      icon: FileSpreadsheet,
    },
    {
      id: 'settings' as NavItem,
      label: 'System Configuration',
      icon: Settings,
    },
  ];

  return (
    <aside className="w-60 flex-shrink-0 border-r border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 flex flex-col justify-between h-screen select-none transition-colors">
      <div>
        {/* Brand Header */}
        <div className="h-14 px-4 flex items-center gap-2.5 border-b border-slate-200 dark:border-slate-800">
          <div className="h-7 w-7 rounded-lg bg-blue-600 text-white flex items-center justify-center font-bold text-xs shadow-xs">
            S
          </div>
          <div className="truncate">
            <h1 className="text-xs font-semibold tracking-tight text-slate-900 dark:text-slate-100 truncate">
              Settlement Operations
            </h1>
            <p className="text-[10px] text-slate-500 dark:text-slate-400 font-medium">
              Reconciliation Platform
            </p>
          </div>
        </div>

        {/* Navigation Section */}
        <div className="p-3">
          <p className="px-2 pb-2 text-[10px] font-semibold uppercase tracking-wider text-slate-400 dark:text-slate-500">
            Workspaces
          </p>
          <nav className="space-y-1">
            {navItems.map((item) => {
              const Icon = item.icon;
              const isActive = currentTab === item.id;
              return (
                <button
                  key={item.id}
                  onClick={() => onSelectTab(item.id)}
                  className={cn(
                    "w-full flex items-center justify-between rounded-lg px-2.5 py-2 text-xs font-medium transition-colors cursor-pointer text-left",
                    isActive
                      ? "bg-slate-900 text-white dark:bg-blue-600 dark:text-white font-semibold [&_svg]:text-white"
                      : "text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800 hover:text-slate-900 dark:hover:text-slate-100"
                  )}
                >
                  <div className="flex items-center gap-2.5 truncate mr-2">
                    <Icon className="h-4 w-4 shrink-0" />
                    <span className="truncate">{item.label}</span>
                  </div>
                  {item.count !== undefined && (
                    <span
                      className={cn(
                        "text-[10px] font-mono px-1.5 py-0.5 rounded-md",
                        isActive
                          ? "bg-white/20 text-white font-medium"
                          : "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-400"
                      )}
                    >
                      {item.count}
                    </span>
                  )}
                </button>
              );
            })}
          </nav>
        </div>
      </div>

      {/* System Status Footer */}
      <div className="p-3 m-2.5 rounded-xl bg-slate-50 dark:bg-slate-800/50 border border-slate-200 dark:border-slate-800 shadow-xs">
        <div className="flex items-center justify-between text-[11px] font-medium text-slate-700 dark:text-slate-300">
          <span className="flex items-center gap-1.5">
            <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
            Local Engine
          </span>
          <span className="font-mono text-[10px] text-slate-400">Offline</span>
        </div>
        <div className="mt-1 text-[10px] font-mono text-slate-500 dark:text-slate-400 truncate">
          settlements.db • SQLite
        </div>
      </div>
    </aside>
  );
}
