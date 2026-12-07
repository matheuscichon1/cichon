CREATE TABLE IF NOT EXISTS ai_audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    empresa_id INTEGER,
    usuario_id INTEGER NOT NULL,
    conversa_id TEXT NOT NULL,
    prompt_usuario TEXT NOT NULL,
    tools_executadas TEXT NOT NULL DEFAULT '[]',
    latencia_ms INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL
);
