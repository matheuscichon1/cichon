import type {
  AiAnswer,
  BatchReviewReport,
  CfopItem,
  DashboardSummary,
  FaqItem,
  NcmResponse,
  NfseServiceItem,
  ReformaItem,
  TechnicalNote,
  User,
} from '../types/api';

async function request<T>(url: string, options: RequestInit = {}): Promise<T> {
  const res = await fetch(url, {
    credentials: 'include',
    ...options,
  });

  if (!res.ok) {
    let detail = `Erro ${res.status}`;
    try {
      const data = await res.json();
      detail = data.detail || data.message || detail;
    } catch {
      // ignore non-json error body
    }
    throw new Error(detail);
  }

  if (res.status === 204) {
    return undefined as T;
  }
  return res.json() as Promise<T>;
}

export const api = {
  auth: {
    me: () => request<User>('/api/auth/me'),
    login: (email: string, password: string) =>
      request<User>('/api/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email, password }),
      }),
    register: (name: string, email: string, whatsapp: string, password: string) =>
      request<User>('/api/auth/register', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name, email, whatsapp, password }),
      }),
    logout: () =>
      request<{ message: string }>('/api/auth/logout', { method: 'POST' }),
    forgotPassword: (email: string) =>
      request<{ message: string }>('/api/auth/forgot-password', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email }),
      }),
    resetPassword: (token: string, password: string) =>
      request<{ message: string }>('/api/auth/reset-password', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ token, password }),
      }),
  },

  review: {
    upload: (files: File[], xsd?: File | null) => {
      const form = new FormData();
      files.forEach((f) => form.append('files', f));
      if (xsd) form.append('xsd', xsd);
      return request<BatchReviewReport>('/api/review', {
        method: 'POST',
        body: form,
      });
    },
    sample: (sampleId: string) =>
      request<BatchReviewReport>(`/api/review/sample/${sampleId}`, {
        method: 'POST',
      }),
  },

  dashboard: {
    summary: () => request<DashboardSummary>('/api/dashboard/summary'),
    technicalNotes: (category = 'ALL', q = '') =>
      request<{ items: TechnicalNote[] }>(
        `/api/technical-notes?category=${encodeURIComponent(category)}&q=${encodeURIComponent(q)}`,
      ),
    runSefazScraper: () =>
      request<{ status?: string; count?: number }>('/api/scrapers/sefaz/run', {
        method: 'POST',
      }),
    runFaqScraper: () =>
      request<{ status?: string; count?: number }>('/api/scrapers/faq/run', {
        method: 'POST',
      }),
  },

  ai: {
    faqs: (q = '', category = 'ALL') =>
      request<{ items: FaqItem[] }>(
        `/api/ai/faqs?q=${encodeURIComponent(q)}&category=${encodeURIComponent(category)}`,
      ),
    ask: (question: string) =>
      request<AiAnswer>('/api/ai/ask', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question }),
      }),
  },

  tables: {
    cfop: (q = '', opType = 'ALL') =>
      request<{ items: CfopItem[] }>(
        `/api/cfop?q=${encodeURIComponent(q)}&op_type=${encodeURIComponent(opType)}`,
      ),
    ncm: (q = '', live = true) =>
      request<NcmResponse>(`/api/ncm?q=${encodeURIComponent(q)}&live=${live}`),
    reforma: (q = '', cst = 'ALL') =>
      request<{ items: ReformaItem[] }>(
        `/api/reforma?q=${encodeURIComponent(q)}&cst=${encodeURIComponent(cst)}`,
      ),
    nfseServices: (q = '', group = 'ALL') =>
      request<{ items: NfseServiceItem[] }>(
        `/api/nfse-services?q=${encodeURIComponent(q)}&group=${encodeURIComponent(group)}`,
      ),
  },
};
