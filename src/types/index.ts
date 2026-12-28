export interface DocumentRecord {
  id: string;
  batch_id: string;
  file_name: string;
  file_type: string;
  file_size: number;
  parent_file_id?: string | null;
  raw_text_file: string;
  raw_text_preview: string;
  full_raw_text?: string;
  row_count: number;
  metadata: Record<string, any>;
  processing_time_ms: number;
  created_at: string;
}

export interface SpreadsheetRow {
  id: string;
  batch_id: string;
  doc_id: string;
  file_name: string;
  sheet_name: string;
  row_index: number;
  row_data: Record<string, any>;
  raw_text: string;
  created_at: string;
}

export interface BatchSummary {
  id: string;
  name: string;
  created_at: string;
  total_files: number;
  total_documents: number;
  total_rows: number;
  status: 'PENDING' | 'PROCESSING' | 'COMPLETED' | 'FAILED';
}

export interface BatchRowsResponse {
  total: number;
  limit: number;
  offset: number;
  sheets: Array<{ sheet_name: string; count: number }>;
  rows: SpreadsheetRow[];
}

export interface TemplateSummary {
  id: string;
  name: string;
  description: string;
  is_default: number;
  created_at: string;
  updated_at: string;
}

export interface CustomRule {
  id: string;
  name: string;
  enabled: boolean;
  rule_type: 'column_compare' | 'excel_lookup' | 'evidence_check' | 'date_diff_check';
  // column_compare
  source_column?: string;
  operator?:
    | 'is_not_empty'
    | 'is_empty'
    | 'equals'
    | 'not_equals'
    | 'greater_than'
    | 'less_than'
    | 'greater_or_equal'
    | 'less_or_equal'
    | 'date_after'
    | 'date_before'
    | 'date_on_or_after'
    | 'date_on_or_before'
    | 'contains'
    | 'not_contains';
  compare_mode?: 'static' | 'column';
  target_value?: string;
  // excel_lookup
  reference_file_keyword?: string;
  source_key_column?: string;
  reference_key_column?: string;
  reference_value_column?: string;
  target_compare_column?: string;
  // evidence_check
  key_columns?: string;
  doc_filter_keyword?: string;
  required_keywords?: string;
  extract_regex?: string;
  // date_diff_check
  start_date_column?: string;
  end_date_column?: string;
  max_days?: number;
  exclude_sundays?: boolean;
  // common
  output_column?: string;
  flag_text: string;
}

export interface TemplateConfig {
  name: string;
  engine_type?: 'receipt_recon' | 'loan_settlement' | 'repo_kit' | 'custom';
  description: string;
  primary_keys: string[];
  anchor_key: string;
  source_sheet: string;
  output_columns: string[];
  rules: {
    // Receipt Recon rules
    cancellation_check?: {
      enabled: boolean;
      trigger_field: string;
      trigger_values: string[];
      remarks_trigger: string;
      require_customer_letter: boolean;
      require_kyc: boolean;
      require_nch_approval: boolean;
      default_caps_status: string;
    };
    deposit_delay_check?: {
      enabled: boolean;
      receipt_date_field: string;
      deposit_date_field: string;
      max_allowed_days: number;
      exclude_sundays: boolean;
      exclude_second_fourth_saturdays: boolean;
      state_holidays: Record<string, string[]>;
    };
    non_working_hours_check?: {
      enabled: boolean;
      timestamp_field: string;
      start_time: string;
      end_time: string;
      flag_text: string;
    };
    split_receipts_check?: {
      enabled: boolean;
      group_by_fields: string[];
      amount_threshold: number;
      flag_text: string;
    };
    agency_allocation_check?: {
      enabled: boolean;
      actual_agency_field: string;
      master_agency_field: string;
      flag_template: string;
    };
    soa_updation_check?: {
      enabled: boolean;
      status_field: string;
      expected_value: string;
      flag_text: string;
    };
    // Loan Settlement rules
    valuation_check?: {
      enabled: boolean;
      check_pdf_valuation_and_idv: boolean;
      allow_link_loan_fallback: boolean;
    };
    offer_letter_check?: {
      enabled: boolean;
      verify_settlement_amount: boolean;
      verify_total_outstanding: boolean;
      verify_instalments: boolean;
      require_letter_after_approval: boolean;
    };
    approval_check?: {
      enabled: boolean;
      require_all_national_managers_per_dfa: boolean;
      require_before_end_of_start_month: boolean;
      check_caps_mis: boolean;
      check_eml_approvals: boolean;
    };
    manager_declaration_check?: {
      enabled: boolean;
      require_loan_no: boolean;
      require_amount: boolean;
      require_instalments: boolean;
      require_due_date: boolean;
      require_downgrade_if_link_loan: boolean;
    };
    // Repo Kit rules
    repokit_pdf_check?: {
      enabled: boolean;
      match_repokit_no: boolean;
      check_agency_stamps: boolean;
    };
    repo_timing_check?: {
      enabled: boolean;
      start_time: string;
      end_time: string;
      require_yard_gap_hours: number;
      check_identical_mileage: boolean;
    };
    issuance_approval_check?: {
      enabled: boolean;
      require_repo_after_approval: boolean;
    };
    lrn_presale_check?: {
      enabled: boolean;
      leave_blank_when_missing: boolean;
    };
    release_docs_check?: {
      enabled: boolean;
      restrict_to_release_cases: boolean;
      require_indemnity_bond: boolean;
      require_bsr_approval: boolean;
    };
    kyc_check?: {
      enabled: boolean;
      allow_pan: boolean;
      flag_aadhaar: boolean;
    };
    inventory_check?: {
      enabled: boolean;
      exempt_surrender_person_blank: boolean;
      require_police_intimation_time: boolean;
    };
  };
  custom_rules?: CustomRule[];
}

export interface TemplateDetail {
  id: string;
  name: string;
  description: string;
  config: TemplateConfig;
  is_default: number;
  created_at: string;
  updated_at: string;
}

export interface ReconciledRow {
  id: string;
  batch_id: string;
  template_id: string;
  sheet_name?: string;
  row_id: string;
  account_number: string;
  receipt_number: string;
  customer_name: string;
  amount: number;
  receipt_date: string;
  deposit_date: string;
  actual_deposit_date: string;
  cancellation_date: string;
  caps_status: string;
  nch_approval: string;
  auditors_remarks: string;
  delay_days: number;
  delay_reason: string;
  is_observation: number;
  observation_type: string;
  evidence_docs: string[];
  row_snapshot: Record<string, any>;
}

export interface ReconciliationSummary {
  total_records: number;
  clean_passes: number;
  total_observations: number;
  breakdown: Record<string, number>;
  sheets_breakdown?: Record<string, { total: number; clean: number; observations: number }>;
  sheets?: string[];
}
