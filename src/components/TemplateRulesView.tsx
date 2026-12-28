import React, { useState, useEffect } from 'react';
import { 
  FileSpreadsheet, 
  Plus, 
  Save, 
  Trash2, 
  Copy, 
  Check, 
  Clock, 
  Calendar, 
  ShieldCheck, 
  AlertCircle, 
  FileText, 
  Users,
  ChevronRight
} from 'lucide-react';
import { Card, CardHeader, CardTitle, CardContent } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { TemplateSummary, TemplateDetail, TemplateConfig, CustomRule } from '@/types';
import { toast } from 'sonner';

export function TemplateRulesView() {
  const [templates, setTemplates] = useState<TemplateSummary[]>([]);
  const [activeTemplateId, setActiveTemplateId] = useState<string | null>(null);
  const [activeTemplate, setActiveTemplate] = useState<TemplateDetail | null>(null);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);

  // Fetch templates list
  const fetchTemplates = async () => {
    try {
      const res = await fetch('/api/templates');
      const data = await res.json();
      setTemplates(data.templates || []);
      if (!activeTemplateId && data.templates?.length > 0) {
        setActiveTemplateId(data.templates[0].id);
      }
    } catch (e) {
      console.error(e);
      toast.error('Failed to load templates');
    }
  };

  // Fetch active template detail
  const fetchTemplateDetail = async (id: string) => {
    setLoading(true);
    try {
      const res = await fetch(`/api/templates/${id}`);
      const data = await res.json();
      setActiveTemplate(data.template || null);
    } catch (e) {
      console.error(e);
      toast.error('Failed to load template configuration');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchTemplates();
  }, []);

  useEffect(() => {
    if (activeTemplateId) {
      fetchTemplateDetail(activeTemplateId);
    }
  }, [activeTemplateId]);

  const handleSave = async () => {
    if (!activeTemplate) return;
    setSaving(true);
    try {
      const res = await fetch(`/api/templates/${activeTemplate.id}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: activeTemplate.name,
          description: activeTemplate.description,
          config: activeTemplate.config,
          is_default: activeTemplate.is_default
        })
      });
      if (!res.ok) throw new Error('Save failed');
      toast.success('Template rules updated successfully');
      fetchTemplates();
    } catch (e: any) {
      toast.error(e.message || 'Error saving template');
    } finally {
      setSaving(false);
    }
  };

  const handleCreateNew = async () => {
    const name = prompt('Enter a name for the new template (e.g., HDFC Settlement, Axis Recon):');
    if (!name || !name.trim()) return;

    try {
      const baseConfig = activeTemplate ? activeTemplate.config : {
        name: name.trim(),
        description: `Settlement rules for ${name.trim()}`,
        primary_keys: ['Account Number', 'Receipt Number', 'Customer Name'],
        anchor_key: 'Receipt Number',
        source_sheet: 'ALL',
        output_columns: ['Actual Deposit Date', 'Receipt Cancelled date', 'Caps status', 'NCH Approval', "Auditor's remarks"],
        rules: {}
      };

      const res = await fetch('/api/templates', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: name.trim(),
          description: `Custom reconciliation template for ${name.trim()}`,
          config: { ...baseConfig, name: name.trim() }
        })
      });

      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Failed to create template');
      toast.success(`Created template "${name.trim()}"`);
      await fetchTemplates();
      setActiveTemplateId(data.template.id);
    } catch (e: any) {
      toast.error(e.message || 'Error creating template');
    }
  };

  const handleDelete = async (id: string) => {
    if (!confirm('Are you sure you want to delete this template?')) return;
    try {
      const res = await fetch(`/api/templates/${id}`, { method: 'DELETE' });
      if (!res.ok) throw new Error('Cannot delete default template');
      toast.success('Template deleted');
      fetchTemplates();
      if (activeTemplateId === id) setActiveTemplateId(null);
    } catch (e: any) {
      toast.error(e.message || 'Delete failed');
    }
  };

  // Helper to mutate nested rule state
  const updateRule = (ruleKey: string, field: string, value: any) => {
    if (!activeTemplate) return;
    setActiveTemplate({
      ...activeTemplate,
      config: {
        ...activeTemplate.config,
        rules: {
          ...activeTemplate.config.rules,
          [ruleKey]: {
            // @ts-ignore
            ...activeTemplate.config.rules[ruleKey],
            [field]: value
          }
        }
      }
    });
  };

  const rules = activeTemplate?.config?.rules || {};
  const engineType = activeTemplate?.config?.engine_type || 'receipt_recon';
  const customRules: CustomRule[] = activeTemplate?.config?.custom_rules || [];

  const handleAddCustomRule = () => {
    if (!activeTemplate) return;
    const newRule: CustomRule = {
      id: `cr_${Date.now()}`,
      name: `Custom Rule ${customRules.length + 1}`,
      enabled: true,
      rule_type: 'column_compare',
      source_column: '',
      operator: 'is_not_empty',
      compare_mode: 'static',
      target_value: '',
      output_column: '',
      flag_text: 'Custom validation check failed'
    };
    setActiveTemplate({
      ...activeTemplate,
      config: {
        ...activeTemplate.config,
        custom_rules: [...customRules, newRule]
      }
    });
  };

  const handleUpdateCustomRule = (ruleId: string, patch: Partial<CustomRule>) => {
    if (!activeTemplate) return;
    setActiveTemplate({
      ...activeTemplate,
      config: {
        ...activeTemplate.config,
        custom_rules: customRules.map((r) => (r.id === ruleId ? { ...r, ...patch } : r))
      }
    });
  };

  const handleDeleteCustomRule = (ruleId: string) => {
    if (!activeTemplate) return;
    setActiveTemplate({
      ...activeTemplate,
      config: {
        ...activeTemplate.config,
        custom_rules: customRules.filter((r) => r.id !== ruleId)
      }
    });
  };

  return (
    <div className="space-y-4">
      {/* Top Banner */}
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 bg-white dark:bg-slate-900 p-4 rounded-xl border border-slate-200 dark:border-slate-800 shadow-xs">
        <div>
          <div className="flex items-center gap-2">
            <span className="text-[10px] font-semibold uppercase tracking-wider px-2 py-0.5 rounded-md bg-emerald-50 dark:bg-emerald-950 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800">
              Rule Configurator
            </span>
            <span className="text-xs text-slate-400 font-mono">Reconciliation Engine</span>
          </div>
          <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100 mt-1">
            Settlement Reconciliation Templates & Logic
          </h2>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Configure validation checks, holiday calendars, working hours, and composite keys for any bank or mandate.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={handleCreateNew}
            className="h-8 text-xs gap-1.5"
          >
            <Plus className="h-3.5 w-3.5" />
            <span>New Template</span>
          </Button>

          <Button
            size="sm"
            onClick={handleSave}
            disabled={saving || !activeTemplate}
            className="h-8 text-xs gap-1.5 bg-emerald-600 hover:bg-emerald-700 text-white"
          >
            <Save className="h-3.5 w-3.5" />
            <span>{saving ? 'Saving...' : 'Save Changes'}</span>
          </Button>
        </div>
      </div>

      {/* Main Grid: Left Template Selector, Right Rule Editor */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* Templates List Sidebar */}
        <div className="lg:col-span-4 space-y-2">
          <Card className="overflow-hidden">
            <CardHeader className="p-4 pb-2 border-b border-slate-200 dark:border-slate-800 bg-slate-50/40 dark:bg-slate-800/20">
              <CardTitle className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                Available Templates
              </CardTitle>
            </CardHeader>
            <CardContent className="p-2 space-y-1">
              {templates.map((tpl) => (
                <div
                  key={tpl.id}
                  onClick={() => setActiveTemplateId(tpl.id)}
                  className={`p-3 rounded-xl cursor-pointer transition-all flex items-center justify-between group ${
                    activeTemplateId === tpl.id
                      ? 'bg-emerald-50/80 dark:bg-emerald-950/40 border border-emerald-200 dark:border-emerald-800/60 text-emerald-950 dark:text-emerald-100'
                      : 'hover:bg-slate-100/60 dark:hover:bg-slate-800/40 border border-transparent text-slate-700 dark:text-slate-300'
                  }`}
                >
                  <div className="truncate flex-1">
                    <div className="flex items-center gap-1.5">
                      <span className="text-xs font-semibold truncate">{tpl.name}</span>
                      {tpl.is_default === 1 && (
                        <Badge variant="secondary" className="text-[9px] px-1 py-0 h-4 bg-emerald-100 dark:bg-emerald-900 text-emerald-800 dark:text-emerald-200">
                          Default
                        </Badge>
                      )}
                    </div>
                    <p className="text-[11px] text-slate-400 truncate mt-0.5">
                      {tpl.description || 'Configured settlement rules'}
                    </p>
                  </div>

                  <div className="flex items-center gap-1">
                    {tpl.is_default !== 1 && (
                      <Button
                        variant="ghost"
                        size="icon"
                        onClick={(e) => {
                          e.stopPropagation();
                          handleDelete(tpl.id);
                        }}
                        className="h-6 w-6 text-slate-400 hover:text-rose-600 opacity-0 group-hover:opacity-100 transition-opacity"
                        title="Delete template"
                      >
                        <Trash2 className="h-3 w-3" />
                      </Button>
                    )}
                    <ChevronRight className="h-3.5 w-3.5 text-slate-400" />
                  </div>
                </div>
              ))}
            </CardContent>
          </Card>
        </div>

        {/* Right Editor Column */}
        <div className="lg:col-span-8 space-y-4">
          {loading || !activeTemplate ? (
            <div className="h-64 flex items-center justify-center text-xs text-slate-400 bg-white/40 dark:bg-slate-900/40 rounded-2xl border border-slate-200 dark:border-slate-800">
              Loading template rules...
            </div>
          ) : (
            <div className="space-y-4">
              {/* Metadata Card */}
              <Card className="p-4 space-y-3">
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                  <div>
                    <label className="text-[11px] font-semibold text-slate-500 uppercase tracking-wider block mb-1">
                      Template Name
                    </label>
                    <input
                      type="text"
                      value={activeTemplate.name}
                      onChange={(e) => setActiveTemplate({ ...activeTemplate, name: e.target.value })}
                      className="w-full text-xs font-medium px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-1 focus:ring-emerald-500"
                    />
                  </div>
                  <div>
                    <label className="text-[11px] font-semibold text-slate-500 uppercase tracking-wider block mb-1">
                      Workflow Engine
                    </label>
                    <select
                      value={engineType}
                      onChange={(e) => setActiveTemplate({
                        ...activeTemplate,
                        config: { ...activeTemplate.config, engine_type: e.target.value as any }
                      })}
                      className="w-full text-xs font-medium px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-1 focus:ring-emerald-500"
                    >
                      <option value="receipt_recon">Receipt Recon (M-CAPS)</option>
                      <option value="loan_settlement">Loan Settlement (YesBank)</option>
                      <option value="repo_kit">Repo Kit (YesBank)</option>
                      <option value="custom">Custom Rules Only</option>
                    </select>
                  </div>
                  <div>
                    <label className="text-[11px] font-semibold text-slate-500 uppercase tracking-wider block mb-1">
                      Primary Anchor Key
                    </label>
                    <input
                      type="text"
                      value={activeTemplate.config.anchor_key || 'Receipt Number'}
                      onChange={(e) => setActiveTemplate({
                        ...activeTemplate,
                        config: { ...activeTemplate.config, anchor_key: e.target.value }
                      })}
                      className="w-full text-xs font-mono font-medium px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-1 focus:ring-emerald-500"
                    />
                  </div>
                </div>

                <div>
                  <label className="text-[11px] font-semibold text-slate-500 uppercase tracking-wider block mb-1">
                    Composite Key Columns (comma-separated)
                  </label>
                  <input
                    type="text"
                    value={(activeTemplate.config.primary_keys || []).join(', ')}
                    onChange={(e) => setActiveTemplate({
                      ...activeTemplate,
                      config: {
                        ...activeTemplate.config,
                        primary_keys: e.target.value.split(',').map((s) => s.trim()).filter(Boolean)
                      }
                    })}
                    className="w-full text-xs font-mono px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-1 focus:ring-emerald-500"
                    placeholder="Loan Number, Regdnum, Settlement ID"
                  />
                </div>
              </Card>

              {engineType === 'loan_settlement' && (
                <>
                  {/* LOAN SETTLEMENT RULE 1: VALUATION */}
                  <Card className="p-4 space-y-3">
                    <div className="flex items-center justify-between pb-2 border-b border-slate-200 dark:border-slate-800">
                      <div className="flex items-center gap-2">
                        <FileText className="h-4 w-4 text-emerald-500" />
                        <div>
                          <h4 className="text-xs font-bold text-slate-900 dark:text-slate-100">
                            1. Valuation Amount & Insurance IDV Check
                          </h4>
                          <p className="text-[11px] text-slate-400">
                            Extracts Valuation / IDV from PDFs matched by Loan No., Regdnum, Chassis No., or Link Loan.
                          </p>
                        </div>
                      </div>
                      <input
                        type="checkbox"
                        checked={rules.valuation_check?.enabled ?? true}
                        onChange={(e) => updateRule('valuation_check', 'enabled', e.target.checked)}
                        className="h-4 w-4 rounded accent-emerald-600"
                      />
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 text-xs">
                      <label className="flex items-center gap-2 p-2 rounded-lg bg-slate-50 dark:bg-slate-800/40 border border-slate-200 dark:border-slate-800 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={rules.valuation_check?.check_pdf_valuation_and_idv ?? true}
                          onChange={(e) => updateRule('valuation_check', 'check_pdf_valuation_and_idv', e.target.checked)}
                          className="accent-emerald-600"
                        />
                        <span>Extract Valuation & Insurance IDV PDFs</span>
                      </label>
                      <label className="flex items-center gap-2 p-2 rounded-lg bg-slate-50 dark:bg-slate-800/40 border border-slate-200 dark:border-slate-800 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={rules.valuation_check?.allow_link_loan_fallback ?? true}
                          onChange={(e) => updateRule('valuation_check', 'allow_link_loan_fallback', e.target.checked)}
                          className="accent-emerald-600"
                        />
                        <span>Match Link Loan No. Fallback</span>
                      </label>
                    </div>
                  </Card>

                  {/* LOAN SETTLEMENT RULE 2: FINAL OFFER LETTER */}
                  <Card className="p-4 space-y-3">
                    <div className="flex items-center justify-between pb-2 border-b border-slate-200 dark:border-slate-800">
                      <div className="flex items-center gap-2">
                        <ShieldCheck className="h-4 w-4 text-blue-500" />
                        <div>
                          <h4 className="text-xs font-bold text-slate-900 dark:text-slate-100">
                            2. Final Offer Letter Verification
                          </h4>
                          <p className="text-[11px] text-slate-400">
                            Validates Settlement Amount, Total Outstanding, Instalments, and Letter Date &ge; Approval Date.
                          </p>
                        </div>
                      </div>
                      <input
                        type="checkbox"
                        checked={rules.offer_letter_check?.enabled ?? true}
                        onChange={(e) => updateRule('offer_letter_check', 'enabled', e.target.checked)}
                        className="h-4 w-4 rounded accent-emerald-600"
                      />
                    </div>
                    <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
                      <label className="flex items-center gap-2 p-2 rounded-lg bg-slate-50 dark:bg-slate-800/40 border border-slate-200 dark:border-slate-800 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={rules.offer_letter_check?.verify_settlement_amount ?? true}
                          onChange={(e) => updateRule('offer_letter_check', 'verify_settlement_amount', e.target.checked)}
                          className="accent-emerald-600"
                        />
                        <span>Settlement Amt</span>
                      </label>
                      <label className="flex items-center gap-2 p-2 rounded-lg bg-slate-50 dark:bg-slate-800/40 border border-slate-200 dark:border-slate-800 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={rules.offer_letter_check?.verify_total_outstanding ?? true}
                          onChange={(e) => updateRule('offer_letter_check', 'verify_total_outstanding', e.target.checked)}
                          className="accent-emerald-600"
                        />
                        <span>Total O/S</span>
                      </label>
                      <label className="flex items-center gap-2 p-2 rounded-lg bg-slate-50 dark:bg-slate-800/40 border border-slate-200 dark:border-slate-800 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={rules.offer_letter_check?.verify_instalments ?? true}
                          onChange={(e) => updateRule('offer_letter_check', 'verify_instalments', e.target.checked)}
                          className="accent-emerald-600"
                        />
                        <span>Instalments</span>
                      </label>
                      <label className="flex items-center gap-2 p-2 rounded-lg bg-slate-50 dark:bg-slate-800/40 border border-slate-200 dark:border-slate-800 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={rules.offer_letter_check?.require_letter_after_approval ?? true}
                          onChange={(e) => updateRule('offer_letter_check', 'require_letter_after_approval', e.target.checked)}
                          className="accent-emerald-600"
                        />
                        <span>After Approval</span>
                      </label>
                    </div>
                  </Card>

                  {/* LOAN SETTLEMENT RULE 3: APPROVALS */}
                  <Card className="p-4 space-y-3">
                    <div className="flex items-center justify-between pb-2 border-b border-slate-200 dark:border-slate-800">
                      <div className="flex items-center gap-2">
                        <Calendar className="h-4 w-4 text-purple-500" />
                        <div>
                          <h4 className="text-xs font-bold text-slate-900 dark:text-slate-100">
                            3. DFA National Manager & CAPS Approvals
                          </h4>
                          <p className="text-[11px] text-slate-400">
                            Cross-checks DFA, Approver Role Master, CAPS MIS, and nested .eml chains before Start Month end.
                          </p>
                        </div>
                      </div>
                      <input
                        type="checkbox"
                        checked={rules.approval_check?.enabled ?? true}
                        onChange={(e) => updateRule('approval_check', 'enabled', e.target.checked)}
                        className="h-4 w-4 rounded accent-emerald-600"
                      />
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs">
                      <label className="flex items-center gap-2 p-2 rounded-lg bg-slate-50 dark:bg-slate-800/40 border border-slate-200 dark:border-slate-800 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={rules.approval_check?.require_all_national_managers_per_dfa ?? true}
                          onChange={(e) => updateRule('approval_check', 'require_all_national_managers_per_dfa', e.target.checked)}
                          className="accent-emerald-600"
                        />
                        <span>Require All National Managers per DFA</span>
                      </label>
                      <label className="flex items-center gap-2 p-2 rounded-lg bg-slate-50 dark:bg-slate-800/40 border border-slate-200 dark:border-slate-800 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={rules.approval_check?.require_before_end_of_start_month ?? true}
                          onChange={(e) => updateRule('approval_check', 'require_before_end_of_start_month', e.target.checked)}
                          className="accent-emerald-600"
                        />
                        <span>Must Approve Before Start Month End</span>
                      </label>
                    </div>
                  </Card>

                  {/* LOAN SETTLEMENT RULE 4: MANAGER DECLARATION */}
                  <Card className="p-4 space-y-3">
                    <div className="flex items-center justify-between pb-2 border-b border-slate-200 dark:border-slate-800">
                      <div className="flex items-center gap-2">
                        <Users className="h-4 w-4 text-amber-500" />
                        <div>
                          <h4 className="text-xs font-bold text-slate-900 dark:text-slate-100">
                            4. Collection Manager Declaration Format Check
                          </h4>
                          <p className="text-[11px] text-slate-400">
                            Verifies Loan No., Amount, Instalments, Due Date, and conditional Link Loan Downgrade clause.
                          </p>
                        </div>
                      </div>
                      <input
                        type="checkbox"
                        checked={rules.manager_declaration_check?.enabled ?? true}
                        onChange={(e) => updateRule('manager_declaration_check', 'enabled', e.target.checked)}
                        className="h-4 w-4 rounded accent-emerald-600"
                      />
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs">
                      <label className="flex items-center gap-2 p-2 rounded-lg bg-slate-50 dark:bg-slate-800/40 border border-slate-200 dark:border-slate-800 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={rules.manager_declaration_check?.require_downgrade_if_link_loan ?? true}
                          onChange={(e) => updateRule('manager_declaration_check', 'require_downgrade_if_link_loan', e.target.checked)}
                          className="accent-emerald-600"
                        />
                        <span>Require Downgrade Clause Only If Link Loan Exists</span>
                      </label>
                      <label className="flex items-center gap-2 p-2 rounded-lg bg-slate-50 dark:bg-slate-800/40 border border-slate-200 dark:border-slate-800 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={rules.manager_declaration_check?.require_due_date ?? true}
                          onChange={(e) => updateRule('manager_declaration_check', 'require_due_date', e.target.checked)}
                          className="accent-emerald-600"
                        />
                        <span>Verify Loan No., Instalments & Due Date</span>
                      </label>
                    </div>
                  </Card>
                </>
              )}

              {engineType === 'repo_kit' && (
                <>
                  <Card className="p-4 space-y-3">
                    <div className="flex items-center justify-between pb-2 border-b border-slate-200 dark:border-slate-800">
                      <div className="flex items-center gap-2">
                        <FileText className="h-4 w-4 text-emerald-500" />
                        <div>
                          <h4 className="text-xs font-bold text-slate-900 dark:text-slate-100">
                            1. Repokit PDF &amp; Replicate No. Verification
                          </h4>
                          <p className="text-[11px] text-slate-400">
                            Matches LAN No., Customer Name, and printed Repokit No. vs MIS; marks missing PDFs as Not Found.
                          </p>
                        </div>
                      </div>
                      <input
                        type="checkbox"
                        checked={rules.repokit_pdf_check?.enabled ?? true}
                        onChange={(e) => updateRule('repokit_pdf_check', 'enabled', e.target.checked)}
                        className="h-4 w-4 rounded accent-emerald-600"
                      />
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 text-xs">
                      <label className="flex items-center gap-2 p-2 rounded-lg bg-slate-50 dark:bg-slate-800/40 border border-slate-200 dark:border-slate-800 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={rules.repokit_pdf_check?.match_repokit_no ?? true}
                          onChange={(e) => updateRule('repokit_pdf_check', 'match_repokit_no', e.target.checked)}
                          className="accent-emerald-600"
                        />
                        <span>Verify Repokit / Replicate No. Match</span>
                      </label>
                      <label className="flex items-center gap-2 p-2 rounded-lg bg-slate-50 dark:bg-slate-800/40 border border-slate-200 dark:border-slate-800 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={rules.issuance_approval_check?.require_repo_after_approval ?? true}
                          onChange={(e) => updateRule('issuance_approval_check', 'require_repo_after_approval', e.target.checked)}
                          className="accent-emerald-600"
                        />
                        <span>Require Repo Date &ge; Issuance Approval Date</span>
                      </label>
                    </div>
                  </Card>

                  <Card className="p-4 space-y-3">
                    <div className="flex items-center justify-between pb-2 border-b border-slate-200 dark:border-slate-800">
                      <div className="flex items-center gap-2">
                        <Clock className="h-4 w-4 text-amber-500" />
                        <div>
                          <h4 className="text-xs font-bold text-slate-900 dark:text-slate-100">
                            2. Repo Timing &amp; Inventory Sheet Rules
                          </h4>
                          <p className="text-[11px] text-slate-400">
                            Checks 08:00–19:00 window, yard arrival gap, and exempts blank surrendering person name/sign.
                          </p>
                        </div>
                      </div>
                      <input
                        type="checkbox"
                        checked={rules.repo_timing_check?.enabled ?? true}
                        onChange={(e) => updateRule('repo_timing_check', 'enabled', e.target.checked)}
                        className="h-4 w-4 rounded accent-emerald-600"
                      />
                    </div>
                    <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 text-xs">
                      <div>
                        <label className="text-[11px] text-slate-500 block mb-1">Start Window</label>
                        <input
                          type="text"
                          value={rules.repo_timing_check?.start_time || '08:00'}
                          onChange={(e) => updateRule('repo_timing_check', 'start_time', e.target.value)}
                          className="w-full text-xs font-mono px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900"
                        />
                      </div>
                      <div>
                        <label className="text-[11px] text-slate-500 block mb-1">End Window</label>
                        <input
                          type="text"
                          value={rules.repo_timing_check?.end_time || '19:00'}
                          onChange={(e) => updateRule('repo_timing_check', 'end_time', e.target.value)}
                          className="w-full text-xs font-mono px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900"
                        />
                      </div>
                      <label className="flex items-center gap-2 p-2 rounded-lg bg-slate-50 dark:bg-slate-800/40 border border-slate-200 dark:border-slate-800 cursor-pointer col-span-2 sm:col-span-1">
                        <input
                          type="checkbox"
                          checked={rules.inventory_check?.exempt_surrender_person_blank ?? true}
                          onChange={(e) => updateRule('inventory_check', 'exempt_surrender_person_blank', e.target.checked)}
                          className="accent-emerald-600"
                        />
                        <span>Exempt Blank Surrender Name/Sign</span>
                      </label>
                    </div>
                  </Card>

                  <Card className="p-4 space-y-3">
                    <div className="flex items-center justify-between pb-2 border-b border-slate-200 dark:border-slate-800">
                      <div className="flex items-center gap-2">
                        <ShieldCheck className="h-4 w-4 text-blue-500" />
                        <div>
                          <h4 className="text-xs font-bold text-slate-900 dark:text-slate-100">
                            3. Release Docs, LRN/Pre-Sale &amp; KYC Rules
                          </h4>
                          <p className="text-[11px] text-slate-400">
                            Restricts release checks to Repo Release cases; PAN allowed, Aadhaar flagged; missing LRN/Pre-Sale left blank.
                          </p>
                        </div>
                      </div>
                      <input
                        type="checkbox"
                        checked={rules.release_docs_check?.enabled ?? true}
                        onChange={(e) => updateRule('release_docs_check', 'enabled', e.target.checked)}
                        className="h-4 w-4 rounded accent-emerald-600"
                      />
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 text-xs">
                      <label className="flex items-center gap-2 p-2 rounded-lg bg-slate-50 dark:bg-slate-800/40 border border-slate-200 dark:border-slate-800 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={rules.kyc_check?.flag_aadhaar ?? true}
                          onChange={(e) => updateRule('kyc_check', 'flag_aadhaar', e.target.checked)}
                          className="accent-emerald-600"
                        />
                        <span>Allow PAN Only (Flag Aadhaar as Observation)</span>
                      </label>
                      <label className="flex items-center gap-2 p-2 rounded-lg bg-slate-50 dark:bg-slate-800/40 border border-slate-200 dark:border-slate-800 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={rules.lrn_presale_check?.leave_blank_when_missing ?? true}
                          onChange={(e) => updateRule('lrn_presale_check', 'leave_blank_when_missing', e.target.checked)}
                          className="accent-emerald-600"
                        />
                        <span>Leave Missing LRN / Pre-Sale Blank for Manual Update</span>
                      </label>
                    </div>
                  </Card>
                </>
              )}

              {engineType === 'receipt_recon' && (
                <>

              {/* RULE 1: CANCELLATION CHECK */}
              <Card className="p-4 space-y-3">
                <div className="flex items-center justify-between pb-2 border-b border-slate-200 dark:border-slate-800">
                  <div className="flex items-center gap-2">
                    <FileText className="h-4 w-4 text-rose-500" />
                    <div>
                      <h4 className="text-xs font-bold text-slate-900 dark:text-slate-100">
                        1. Receipt Cancellation & NCH Approval Rule
                      </h4>
                      <p className="text-[11px] text-slate-400">
                        Triangulates signed customer letters, KYC, and bank approval emails.
                      </p>
                    </div>
                  </div>
                  <input
                    type="checkbox"
                    checked={rules.cancellation_check?.enabled ?? true}
                    onChange={(e) => updateRule('cancellation_check', 'enabled', e.target.checked)}
                    className="h-4 w-4 rounded accent-emerald-600"
                  />
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 text-xs">
                  <label className="flex items-center gap-2 p-2 rounded-lg bg-slate-50 dark:bg-slate-800/40 border border-slate-200 dark:border-slate-800 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={rules.cancellation_check?.require_customer_letter ?? true}
                      onChange={(e) => updateRule('cancellation_check', 'require_customer_letter', e.target.checked)}
                      className="accent-emerald-600"
                    />
                    <span>Require Customer Letter</span>
                  </label>

                  <label className="flex items-center gap-2 p-2 rounded-lg bg-slate-50 dark:bg-slate-800/40 border border-slate-200 dark:border-slate-800 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={rules.cancellation_check?.require_kyc ?? true}
                      onChange={(e) => updateRule('cancellation_check', 'require_kyc', e.target.checked)}
                      className="accent-emerald-600"
                    />
                    <span>Require KYC Scan Copy</span>
                  </label>

                  <label className="flex items-center gap-2 p-2 rounded-lg bg-slate-50 dark:bg-slate-800/40 border border-slate-200 dark:border-slate-800 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={rules.cancellation_check?.require_nch_approval ?? true}
                      onChange={(e) => updateRule('cancellation_check', 'require_nch_approval', e.target.checked)}
                      className="accent-emerald-600"
                    />
                    <span>Require Bank NCH Approval</span>
                  </label>
                </div>
              </Card>

              {/* RULE 2: DELAY & HOLIDAYS */}
              <Card className="p-4 space-y-3">
                <div className="flex items-center justify-between pb-2 border-b border-slate-200 dark:border-slate-800">
                  <div className="flex items-center gap-2">
                    <Calendar className="h-4 w-4 text-emerald-500" />
                    <div>
                      <h4 className="text-xs font-bold text-slate-900 dark:text-slate-100">
                        2. Deposit Delay & Bank Holiday Deductor
                      </h4>
                      <p className="text-[11px] text-slate-400">
                        Subtracts weekends and gazetted state holidays when evaluating deposit delays.
                      </p>
                    </div>
                  </div>
                  <input
                    type="checkbox"
                    checked={rules.deposit_delay_check?.enabled ?? true}
                    onChange={(e) => updateRule('deposit_delay_check', 'enabled', e.target.checked)}
                    className="h-4 w-4 rounded accent-emerald-600"
                  />
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                  <div>
                    <label className="text-[11px] text-slate-500 block mb-1">Max Allowed Transit Days</label>
                    <input
                      type="number"
                      value={rules.deposit_delay_check?.max_allowed_days ?? 1}
                      onChange={(e) => updateRule('deposit_delay_check', 'max_allowed_days', Number(e.target.value))}
                      className="w-full text-xs px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900"
                    />
                  </div>

                  <div className="flex flex-col justify-end gap-1.5">
                    <label className="flex items-center gap-2 text-xs">
                      <input
                        type="checkbox"
                        checked={rules.deposit_delay_check?.exclude_sundays ?? true}
                        onChange={(e) => updateRule('deposit_delay_check', 'exclude_sundays', e.target.checked)}
                        className="accent-emerald-600"
                      />
                      <span>Exclude Sundays from Delay</span>
                    </label>
                    <label className="flex items-center gap-2 text-xs">
                      <input
                        type="checkbox"
                        checked={rules.deposit_delay_check?.exclude_second_fourth_saturdays ?? true}
                        onChange={(e) => updateRule('deposit_delay_check', 'exclude_second_fourth_saturdays', e.target.checked)}
                        className="accent-emerald-600"
                      />
                      <span>Exclude 2nd & 4th Saturdays</span>
                    </label>
                  </div>
                </div>
              </Card>

              {/* RULE 3: WORKING HOURS */}
              <Card className="p-4 space-y-3">
                <div className="flex items-center justify-between pb-2 border-b border-slate-200 dark:border-slate-800">
                  <div className="flex items-center gap-2">
                    <Clock className="h-4 w-4 text-amber-500" />
                    <div>
                      <h4 className="text-xs font-bold text-slate-900 dark:text-slate-100">
                        3. Permissible Collection Hours Window
                      </h4>
                      <p className="text-[11px] text-slate-400">
                        Flags receipts generated outside standard operational hours.
                      </p>
                    </div>
                  </div>
                  <input
                    type="checkbox"
                    checked={rules.non_working_hours_check?.enabled ?? true}
                    onChange={(e) => updateRule('non_working_hours_check', 'enabled', e.target.checked)}
                    className="h-4 w-4 rounded accent-emerald-600"
                  />
                </div>

                <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 text-xs">
                  <div>
                    <label className="text-[11px] text-slate-500 block mb-1">Permissible Start</label>
                    <input
                      type="text"
                      value={rules.non_working_hours_check?.start_time || '08:00'}
                      onChange={(e) => updateRule('non_working_hours_check', 'start_time', e.target.value)}
                      className="w-full text-xs font-mono px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900"
                    />
                  </div>
                  <div>
                    <label className="text-[11px] text-slate-500 block mb-1">Permissible End</label>
                    <input
                      type="text"
                      value={rules.non_working_hours_check?.end_time || '19:00'}
                      onChange={(e) => updateRule('non_working_hours_check', 'end_time', e.target.value)}
                      className="w-full text-xs font-mono px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900"
                    />
                  </div>
                  <div className="col-span-2 sm:col-span-1">
                    <label className="text-[11px] text-slate-500 block mb-1">Audit Observation Text</label>
                    <input
                      type="text"
                      value={rules.non_working_hours_check?.flag_text || 'M-CAPS Receipt created in Non-Working Hours'}
                      onChange={(e) => updateRule('non_working_hours_check', 'flag_text', e.target.value)}
                      className="w-full text-xs px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 truncate"
                    />
                  </div>
                </div>
              </Card>

              {/* RULE 4: SPLIT RECEIPTS */}
              <Card className="p-4 space-y-3">
                <div className="flex items-center justify-between pb-2 border-b border-slate-200 dark:border-slate-800">
                  <div className="flex items-center gap-2">
                    <ShieldCheck className="h-4 w-4 text-blue-500" />
                    <div>
                      <h4 className="text-xs font-bold text-slate-900 dark:text-slate-100">
                        4. Multiple Receipts on Single Account (Split Threshold)
                      </h4>
                      <p className="text-[11px] text-slate-400">
                        Detects multiple collections on the same loan account within the same day under the limit.
                      </p>
                    </div>
                  </div>
                  <input
                    type="checkbox"
                    checked={rules.split_receipts_check?.enabled ?? true}
                    onChange={(e) => updateRule('split_receipts_check', 'enabled', e.target.checked)}
                    className="h-4 w-4 rounded accent-emerald-600"
                  />
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                  <div>
                    <label className="text-[11px] text-slate-500 block mb-1">Per-Receipt Limit Threshold (₹)</label>
                    <input
                      type="number"
                      value={rules.split_receipts_check?.amount_threshold ?? 50000}
                      onChange={(e) => updateRule('split_receipts_check', 'amount_threshold', Number(e.target.value))}
                      className="w-full text-xs font-mono px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900"
                    />
                  </div>
                  <div>
                    <label className="text-[11px] text-slate-500 block mb-1">Observation Remark</label>
                    <input
                      type="text"
                      value={rules.split_receipts_check?.flag_text || 'Multiple receipt issued by FOS/agency on a single account for collection of less than or equal to 50K'}
                      onChange={(e) => updateRule('split_receipts_check', 'flag_text', e.target.value)}
                      className="w-full text-xs px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 truncate"
                    />
                  </div>
                </div>
              </Card>

              {/* RULE 5: AGENCY ALLOCATION */}
              <Card className="p-4 space-y-3">
                <div className="flex items-center justify-between pb-2 border-b border-slate-200 dark:border-slate-800">
                  <div className="flex items-center gap-2">
                    <Users className="h-4 w-4 text-purple-500" />
                    <div>
                      <h4 className="text-xs font-bold text-slate-900 dark:text-slate-100">
                        5. Agency Allocation Mismatch (DPD Master Cross-Check)
                      </h4>
                      <p className="text-[11px] text-slate-400">
                        Flags transactions when the collecting agency does not match the allocated DPD Master.
                      </p>
                    </div>
                  </div>
                  <input
                    type="checkbox"
                    checked={rules.agency_allocation_check?.enabled ?? true}
                    onChange={(e) => updateRule('agency_allocation_check', 'enabled', e.target.checked)}
                    className="h-4 w-4 rounded accent-emerald-600"
                  />
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                  <div>
                    <label className="text-[11px] text-slate-500 block mb-1">Actual Agency Column</label>
                    <input
                      type="text"
                      value={rules.agency_allocation_check?.actual_agency_field || 'Agency Name'}
                      onChange={(e) => updateRule('agency_allocation_check', 'actual_agency_field', e.target.value)}
                      className="w-full text-xs px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900"
                    />
                  </div>
                  <div>
                    <label className="text-[11px] text-slate-500 block mb-1">DPD Master Agency Column</label>
                    <input
                      type="text"
                      value={rules.agency_allocation_check?.master_agency_field || 'Agency Name (As per DPD Master)'}
                      onChange={(e) => updateRule('agency_allocation_check', 'master_agency_field', e.target.value)}
                      className="w-full text-xs px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900"
                    />
                  </div>
                </div>
              </Card>
                </>
              )}

              {/* CUSTOM NO-CODE RULE BUILDER */}
              <Card className="p-4 space-y-3 border-dashed border-2 border-emerald-200 dark:border-emerald-900/60">
                <div className="flex items-center justify-between pb-2 border-b border-slate-200 dark:border-slate-800">
                  <div>
                    <h4 className="text-xs font-bold text-slate-900 dark:text-slate-100">
                      Custom No-Code Rules ({customRules.length})
                    </h4>
                    <p className="text-[11px] text-slate-500 dark:text-slate-400">
                      Add your own validation rules without writing code. Rules execute automatically on every row and append observations or output columns.
                    </p>
                  </div>
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={handleAddCustomRule}
                    className="h-7 text-xs gap-1 border-emerald-300 text-emerald-700 hover:bg-emerald-50 dark:border-emerald-800 dark:text-emerald-300"
                  >
                    <Plus className="h-3.5 w-3.5" />
                    <span>Add Custom Rule</span>
                  </Button>
                </div>

                {customRules.length === 0 ? (
                  <div className="text-center py-6 text-xs text-slate-400">
                    No custom rules added yet. Click &ldquo;Add Custom Rule&rdquo; to define a column check, cross-Excel lookup, PDF/Email evidence check, or date SLA rule.
                  </div>
                ) : (
                  <div className="space-y-3">
                    {customRules.map((cr, idx) => (
                      <div
                        key={cr.id}
                        className="p-3 rounded-xl bg-slate-50/70 dark:bg-slate-800/40 border border-slate-200 dark:border-slate-700 space-y-2.5"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-2 flex-1 min-w-[200px]">
                            <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-200 dark:bg-slate-700 text-slate-700 dark:text-slate-200">
                              #{idx + 1}
                            </span>
                            <input
                              type="text"
                              value={cr.name}
                              onChange={(e) => handleUpdateCustomRule(cr.id, { name: e.target.value })}
                              className="flex-1 text-xs font-semibold px-2.5 py-1 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900"
                              placeholder="Rule name"
                            />
                          </div>
                          <div className="flex items-center gap-2">
                            <select
                              value={cr.rule_type}
                              onChange={(e) => handleUpdateCustomRule(cr.id, { rule_type: e.target.value as any })}
                              className="text-xs px-2.5 py-1 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900"
                            >
                              <option value="column_compare">Column Comparison</option>
                              <option value="excel_lookup">Cross-Excel Lookup</option>
                              <option value="evidence_check">PDF / Email / Image Evidence</option>
                              <option value="date_diff_check">Date SLA / Difference</option>
                            </select>
                            <input
                              type="checkbox"
                              checked={cr.enabled}
                              onChange={(e) => handleUpdateCustomRule(cr.id, { enabled: e.target.checked })}
                              className="h-4 w-4 accent-emerald-600"
                              title="Enable/Disable rule"
                            />
                            <Button
                              variant="ghost"
                              size="icon"
                              onClick={() => handleDeleteCustomRule(cr.id)}
                              className="h-6 w-6 text-slate-400 hover:text-rose-600"
                              title="Delete custom rule"
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </Button>
                          </div>
                        </div>

                        {cr.rule_type === 'column_compare' && (
                          <div className="grid grid-cols-1 sm:grid-cols-4 gap-2 text-xs">
                            <div>
                              <label className="text-[10px] text-slate-500 block mb-0.5">Source Column</label>
                              <input
                                type="text"
                                value={cr.source_column || ''}
                                onChange={(e) => handleUpdateCustomRule(cr.id, { source_column: e.target.value })}
                                placeholder="e.g. Settlement Amount"
                                className="w-full text-xs px-2.5 py-1 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900"
                              />
                            </div>
                            <div>
                              <label className="text-[10px] text-slate-500 block mb-0.5">Condition (Must Pass)</label>
                              <select
                                value={cr.operator || 'is_not_empty'}
                                onChange={(e) => handleUpdateCustomRule(cr.id, { operator: e.target.value as any })}
                                className="w-full text-xs px-2 py-1 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900"
                              >
                                <option value="is_not_empty">Is Not Empty</option>
                                <option value="is_empty">Is Empty</option>
                                <option value="equals">Equals (=)</option>
                                <option value="not_equals">Not Equals (!=)</option>
                                <option value="greater_than">Greater Than (&gt;)</option>
                                <option value="less_than">Less Than (&lt;)</option>
                                <option value="greater_or_equal">Greater or Equal (&ge;)</option>
                                <option value="less_or_equal">Less or Equal (&le;)</option>
                                <option value="date_on_or_after">Date On/After</option>
                                <option value="date_on_or_before">Date On/Before</option>
                                <option value="contains">Contains Text</option>
                              </select>
                            </div>
                            <div>
                              <label className="text-[10px] text-slate-500 block mb-0.5">Compare Mode</label>
                              <select
                                value={cr.compare_mode || 'static'}
                                onChange={(e) => handleUpdateCustomRule(cr.id, { compare_mode: e.target.value as any })}
                                className="w-full text-xs px-2 py-1 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900"
                              >
                                <option value="static">Static Value</option>
                                <option value="column">Another Column</option>
                              </select>
                            </div>
                            <div>
                              <label className="text-[10px] text-slate-500 block mb-0.5">Target Value / Column</label>
                              <input
                                type="text"
                                value={cr.target_value || ''}
                                onChange={(e) => handleUpdateCustomRule(cr.id, { target_value: e.target.value })}
                                placeholder={cr.compare_mode === 'column' ? 'e.g. Total Outstanding' : 'e.g. 50000'}
                                className="w-full text-xs px-2.5 py-1 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900"
                              />
                            </div>
                          </div>
                        )}

                        {cr.rule_type === 'excel_lookup' && (
                          <div className="grid grid-cols-1 sm:grid-cols-4 gap-2 text-xs">
                            <div>
                              <label className="text-[10px] text-slate-500 block mb-0.5">Reference File Keyword</label>
                              <input
                                type="text"
                                value={cr.reference_file_keyword || ''}
                                onChange={(e) => handleUpdateCustomRule(cr.id, { reference_file_keyword: e.target.value })}
                                placeholder="e.g. CAPS MIS"
                                className="w-full text-xs px-2.5 py-1 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900"
                              />
                            </div>
                            <div>
                              <label className="text-[10px] text-slate-500 block mb-0.5">Target Key Column</label>
                              <input
                                type="text"
                                value={cr.source_key_column || ''}
                                onChange={(e) => handleUpdateCustomRule(cr.id, { source_key_column: e.target.value })}
                                placeholder="e.g. Settlement ID"
                                className="w-full text-xs px-2.5 py-1 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900"
                              />
                            </div>
                            <div>
                              <label className="text-[10px] text-slate-500 block mb-0.5">Ref Key Column</label>
                              <input
                                type="text"
                                value={cr.reference_key_column || ''}
                                onChange={(e) => handleUpdateCustomRule(cr.id, { reference_key_column: e.target.value })}
                                placeholder="e.g. Settlement ID"
                                className="w-full text-xs px-2.5 py-1 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900"
                              />
                            </div>
                            <div>
                              <label className="text-[10px] text-slate-500 block mb-0.5">Ref Value Column</label>
                              <input
                                type="text"
                                value={cr.reference_value_column || ''}
                                onChange={(e) => handleUpdateCustomRule(cr.id, { reference_value_column: e.target.value })}
                                placeholder="e.g. Approval Status"
                                className="w-full text-xs px-2.5 py-1 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900"
                              />
                            </div>
                          </div>
                        )}

                        {cr.rule_type === 'evidence_check' && (
                          <div className="grid grid-cols-1 sm:grid-cols-4 gap-2 text-xs">
                            <div>
                              <label className="text-[10px] text-slate-500 block mb-0.5">Match Key Columns</label>
                              <input
                                type="text"
                                value={cr.key_columns || ''}
                                onChange={(e) => handleUpdateCustomRule(cr.id, { key_columns: e.target.value })}
                                placeholder="Loan Number, Settlement ID"
                                className="w-full text-xs px-2.5 py-1 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900"
                              />
                            </div>
                            <div>
                              <label className="text-[10px] text-slate-500 block mb-0.5">Doc Filter Keyword</label>
                              <input
                                type="text"
                                value={cr.doc_filter_keyword || ''}
                                onChange={(e) => handleUpdateCustomRule(cr.id, { doc_filter_keyword: e.target.value })}
                                placeholder="e.g. offer letter"
                                className="w-full text-xs px-2.5 py-1 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900"
                              />
                            </div>
                            <div>
                              <label className="text-[10px] text-slate-500 block mb-0.5">Required Keywords</label>
                              <input
                                type="text"
                                value={cr.required_keywords || ''}
                                onChange={(e) => handleUpdateCustomRule(cr.id, { required_keywords: e.target.value })}
                                placeholder="approved, confirmed"
                                className="w-full text-xs px-2.5 py-1 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900"
                              />
                            </div>
                            <div>
                              <label className="text-[10px] text-slate-500 block mb-0.5">Extract Regex (Optional)</label>
                              <input
                                type="text"
                                value={cr.extract_regex || ''}
                                onChange={(e) => handleUpdateCustomRule(cr.id, { extract_regex: e.target.value })}
                                placeholder="Amount:\s*([\d,]+)"
                                className="w-full text-xs font-mono px-2.5 py-1 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900"
                              />
                            </div>
                          </div>
                        )}

                        {cr.rule_type === 'date_diff_check' && (
                          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 text-xs">
                            <div>
                              <label className="text-[10px] text-slate-500 block mb-0.5">Start Date Column</label>
                              <input
                                type="text"
                                value={cr.start_date_column || ''}
                                onChange={(e) => handleUpdateCustomRule(cr.id, { start_date_column: e.target.value })}
                                placeholder="e.g. Approval Date"
                                className="w-full text-xs px-2.5 py-1 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900"
                              />
                            </div>
                            <div>
                              <label className="text-[10px] text-slate-500 block mb-0.5">End Date Column</label>
                              <input
                                type="text"
                                value={cr.end_date_column || ''}
                                onChange={(e) => handleUpdateCustomRule(cr.id, { end_date_column: e.target.value })}
                                placeholder="e.g. Offer Letter Date"
                                className="w-full text-xs px-2.5 py-1 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900"
                              />
                            </div>
                            <div>
                              <label className="text-[10px] text-slate-500 block mb-0.5">Max Allowed Days</label>
                              <input
                                type="number"
                                value={cr.max_days ?? 1}
                                onChange={(e) => handleUpdateCustomRule(cr.id, { max_days: Number(e.target.value) })}
                                className="w-full text-xs px-2.5 py-1 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900"
                              />
                            </div>
                          </div>
                        )}

                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs pt-1">
                          <div>
                            <label className="text-[10px] text-slate-500 block mb-0.5">Output Column to Append (Optional)</label>
                            <input
                              type="text"
                              value={cr.output_column || ''}
                              onChange={(e) => handleUpdateCustomRule(cr.id, { output_column: e.target.value })}
                              placeholder="e.g. Custom Check Status"
                              className="w-full text-xs px-2.5 py-1 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900"
                            />
                          </div>
                          <div>
                            <label className="text-[10px] text-slate-500 block mb-0.5">Observation Remark (If Failed)</label>
                            <input
                              type="text"
                              value={cr.flag_text}
                              onChange={(e) => handleUpdateCustomRule(cr.id, { flag_text: e.target.value })}
                              placeholder="Remark added to Final Observations"
                              className="w-full text-xs px-2.5 py-1 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900"
                            />
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </Card>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
