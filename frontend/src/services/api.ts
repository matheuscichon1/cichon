import type {
  A1CertificateMeta,
  ChatAttachment,
  ChatResponse,
  ChatSession,
  ChatSessionDetail,
  RichBlock,
  SettingsOverview,
  ToolEvent,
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

export interface StreamCallbacks {
  onSession?: (data: { session_id: string; session_title: string }) => void;
  onStatus?: (data: { tool: string; label: string }) => void;
  onToolResult?: (data: ToolEvent & { rich_blocks?: RichBlock[] }) => void;
  onDelta?: (text: string) => void;
  onDone?: (data: ChatResponse) => void;
}

export const api = {
  fiscal: {
    alerts: () =>
      request<{ items: RichBlock[] }>('/api/fiscal/alerts'),
  },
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

  chat: {
    listSessions: () => request<{ items: ChatSession[] }>('/api/chat/sessions'),
    createSession: () =>
      request<ChatSession>('/api/chat/sessions', { method: 'POST' }),
    getSession: (sessionId: string) =>
      request<ChatSessionDetail>(`/api/chat/sessions/${encodeURIComponent(sessionId)}`),
    deleteSession: (sessionId: string) =>
      request<{ status: string }>(`/api/chat/sessions/${encodeURIComponent(sessionId)}`, {
        method: 'DELETE',
      }),
    uploadAttachments: (files: File[], sessionId?: string | null) => {
      const form = new FormData();
      files.forEach((f) => form.append('files', f));
      const qs = sessionId ? `?session_id=${encodeURIComponent(sessionId)}` : '';
      return request<{ items: ChatAttachment[] }>(`/api/chat/attachments${qs}`, {
        method: 'POST',
        body: form,
      });
    },
    streamMessage: async (
      payload: { message: string; session_id?: string | null; attachment_ids?: string[] },
      callbacks: StreamCallbacks,
    ): Promise<void> => {
      const res = await fetch('/api/chat/stream', {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          message: payload.message,
          session_id: payload.session_id ?? null,
          attachment_ids: payload.attachment_ids ?? [],
        }),
      });

      if (!res.ok) {
        let detail = `Erro ${res.status}`;
        try {
          const err = await res.json();
          detail = err.detail || err.message || detail;
        } catch {
          // ignore
        }
        throw new Error(detail);
      }

      if (!res.body) {
        throw new Error('Streaming indisponível no navegador.');
      }

      const reader = res.body.getReader();
      const decoder = new TextDecoder('utf-8');
      let buffer = '';

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        const frames = buffer.split('\n\n');
        buffer = frames.pop() ?? '';

        for (const frame of frames) {
          if (!frame.trim()) continue;
          let eventName = 'message';
          const dataLines: string[] = [];
          for (const line of frame.split('\n')) {
            if (line.startsWith('event:')) {
              eventName = line.slice(6).trim();
            } else if (line.startsWith('data:')) {
              dataLines.push(line.slice(5).trim());
            }
          }
          if (dataLines.length === 0) continue;
          const parsed = JSON.parse(dataLines.join('\n'));
          if (eventName === 'session') callbacks.onSession?.(parsed);
          else if (eventName === 'status') callbacks.onStatus?.(parsed);
          else if (eventName === 'tool_result') callbacks.onToolResult?.(parsed);
          else if (eventName === 'delta') callbacks.onDelta?.(parsed.text ?? '');
          else if (eventName === 'done') callbacks.onDone?.(parsed);
        }
      }
    },
  },

  settings: {
    overview: () => request<SettingsOverview>('/api/settings/overview'),
    uploadCertificate: (file: File, password: string, companyCnpj = '') => {
      const form = new FormData();
      form.append('file', file);
      form.append('password', password);
      if (companyCnpj) form.append('company_cnpj', companyCnpj);
      return request<A1CertificateMeta>('/api/settings/certificate', {
        method: 'POST',
        body: form,
      });
    },
    deleteCertificate: () =>
      request<{ status: string }>('/api/settings/certificate', {
        method: 'DELETE',
      }),
    createCompany: (payload: {
      cnpj: string;
      razao_social: string;
      uf: string;
      regime_tributario: string;
      atividade_principal: string;
      regras_especificas: string;
    }) =>
      request<{ status: string; cnpj: string; razao_social: string }>(
        '/api/enterprise/companies',
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        },
      ),
  },
};
