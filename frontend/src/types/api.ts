export interface User {
  id: number;
  name: string;
  email: string;
  whatsapp?: string;
}

export interface ToolEvent {
  tool: string;
  status_label: string;
  ok: boolean;
  summary: string;
}

export interface RichBlock {
  type:
    | 'kpi_grid'
    | 'kpi_row'
    | 'table'
    | 'badges'
    | 'issue_list'
    | 'alert'
    | 'alert_banner'
    | 'chart'
    | 'action_confirm'
    | 'file_download'
    | 'legal_citation'
    | 'detail_card';
  title?: string | null;
  data: Record<string, unknown>;
  norma?: string | null;
  dispositivo?: string | null;
  vigencia_badge?: { label: string; variant: string } | null;
  abrangencia?: string | null;
  resumo_pratico?: string | null;
  texto_literal?: string | null;
  url_oficial?: string | null;
  severity?: string | null;
  description?: string | null;
  action_query?: string | null;
  columns?: Array<{ key: string; label: string; format?: string; badge?: boolean }> | null;
  rows?: Array<Record<string, unknown>> | null;
}

export interface ChatAttachment {
  id: string;
  filename: string;
  content_type?: string;
  size_bytes: number;
}

export interface ChatMessage {
  id: number;
  role: 'user' | 'assistant';
  content: string;
  tool_events: ToolEvent[];
  rich_blocks: RichBlock[];
  followups: string[];
  attachments: ChatAttachment[];
  created_at: number;
}

export interface ChatSession {
  id: string;
  title: string;
  created_at: number;
  updated_at: number;
  message_count?: number;
}

export interface ChatSessionDetail extends ChatSession {
  messages: ChatMessage[];
}

export interface ChatResponse {
  session_id: string;
  session_title: string;
  message_id: number;
  reply: string;
  tool_events: ToolEvent[];
  rich_blocks: RichBlock[];
  followups: string[];
  model_used: string;
}

export interface A1CertificateMeta {
  configured: boolean;
  filename?: string;
  company_cnpj?: string;
  subject_cn?: string;
  issuer_cn?: string;
  valid_until?: string;
  uploaded_at?: number;
}

export interface CompanyItem {
  id: number;
  cnpj: string;
  razao_social: string;
  uf: string;
  regime_tributario: string;
  atividade_principal?: string;
  regras_especificas?: string;
  access_profile?: 'ADMIN' | 'OPERADOR_FISCAL' | 'CONSULTA';
  created_at: number;
}

export interface SettingsOverview {
  certificate_a1: A1CertificateMeta;
  companies: CompanyItem[];
  access_profile: 'ADMIN' | 'OPERADOR_FISCAL' | 'CONSULTA';
}

export interface BaseLegalItem {
  id?: number;
  tipo: string;
  numero: string;
  ano: number | string;
  titulo: string;
  esfera?: string | null;
  uf?: string | null;
  status_vigencia?: string | null;
  url_oficial?: string | null;
  atualizado_em?: string | null;
  dispositivos_indexados?: number;
}

export interface CompanyImapSettings {
  empresa_id: number;
  empresa: string;
  host: string;
  porta: number | string;
  usuario: string;
  pasta: string;
  ativo: boolean;
  senha_configurada: boolean;
}
