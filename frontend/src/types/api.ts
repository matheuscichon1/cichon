export interface User {
  id: number;
  name: string;
  email: string;
  whatsapp?: string;
}

export interface Issue {
  code: string;
  severity: 'ERROR' | 'WARNING' | 'INFO';
  category: string;
  message: string;
  field?: string | null;
  location?: string | null;
  expected?: string | null;
  actual?: string | null;
  suggestion?: string | null;
}

export interface DocumentReview {
  filename: string;
  doc_type: string;
  status: 'APROVADA' | 'ALERTAS' | 'REJEITADA';
  access_key?: string | null;
  emitter?: string | null;
  recipient?: string | null;
  total_value?: number | null;
  error_count: number;
  warning_count: number;
  info_count: number;
  issues: Issue[];
}

export interface BatchReviewReport {
  total_documents: number;
  approved_count: number;
  warning_count: number;
  rejected_count: number;
  documents: DocumentReview[];
}

export interface TechnicalNote {
  id?: number;
  title: string;
  category: string;
  published_at?: string;
  summary: string;
  url?: string;
}

export interface DashboardSummary {
  total_batches?: number;
  total_documents: number;
  approved_count: number;
  warning_count: number;
  rejected_count: number;
  recent_batches?: Array<{
    id: number;
    created_at: string;
    total_documents: number;
    approved_count: number;
    warning_count: number;
    rejected_count: number;
  }>;
  technical_notes_count?: number;
}

export interface FaqItem {
  id?: number;
  category: string;
  code?: string;
  question: string;
  answer: string;
  source?: string;
}

export interface AiAnswer {
  answer: string;
  matches: FaqItem[];
}

export interface CfopItem {
  code: string;
  type: string;
  description: string;
  notes?: string;
}

export interface NcmItem {
  code: string;
  description: string;
  source?: string;
}

export interface NcmResponse {
  items: NcmItem[];
  source?: string;
}

export interface ReformaItem {
  cIndOp: string;
  operacao: string;
  local_operacao?: string;
  cst: string;
  cst_desc?: string;
  cClassTrib: string;
  cClassTrib_desc?: string;
  base_legal?: string;
}

export interface NfseServiceItem {
  code: string;
  group: string;
  description: string;
  nbs?: string;
  cIndOp?: string;
  aliquota?: string;
}
