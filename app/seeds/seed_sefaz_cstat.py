"""Schema e seed inicial para o catálogo de retornos cStat da SEFAZ."""

from __future__ import annotations

import json
import time
from typing import Any

from app.auth.db import get_conn


SEFAZ_CSTAT_SEED = (
    ("100", "Autorizado o uso da NF-e", "AUTORIZACAO", "protNFe/infProt", ["cStat", "xMotivo", "chNFe", "nProt"], "A NF-e foi autorizada pela SEFAZ.", "Não altere o XML autorizado; armazene a chave de acesso e o protocolo.", False, "MOC NF-e 4.00"),
    ("101", "Cancelamento de NF-e homologado", "EVENTO", "retEvento/infEvento", ["cStat", "xMotivo", "chNFe", "nProt"], "O evento de cancelamento foi homologado.", "Atualize o status do documento e mantenha o protocolo do evento.", False, "MOC NF-e 4.00"),
    ("102", "Inutilização de número homologada", "EVENTO", "retInutNFe/infInut", ["cStat", "xMotivo", "nProt"], "A faixa de numeração foi inutilizada pela SEFAZ.", "Registre o protocolo e não reutilize os números inutilizados.", False, "MOC NF-e 4.00"),
    ("103", "Lote recebido com sucesso", "SERVICO", "retEnviNFe", ["cStat", "xMotivo", "nRec"], "O lote foi recebido e aguarda processamento.", "Consulte o recibo do lote antes de retransmitir as NF-e.", False, "MOC NF-e 4.00"),
    ("104", "Lote processado", "SERVICO", "retEnviNFe", ["cStat", "xMotivo"], "A SEFAZ concluiu o processamento do lote.", "Verifique os protocolos individuais retornados para cada NF-e.", False, "MOC NF-e 4.00"),
    ("105", "Lote em processamento", "SERVICO", "retEnviNFe", ["cStat", "xMotivo", "nRec"], "O processamento do lote ainda não foi concluído.", "Aguarde e consulte o recibo; evite reenviar o mesmo lote.", False, "MOC NF-e 4.00"),
    ("106", "Lote não localizado", "SERVICO", "retConsReciNFe", ["cStat", "xMotivo", "nRec"], "O recibo informado não foi localizado pela SEFAZ.", "Confira o número do recibo e a UF autorizadora antes de consultar novamente.", False, "MOC NF-e 4.00"),
    ("107", "Serviço em operação", "SERVICO", "retConsStatServ", ["cStat", "xMotivo"], "O serviço consultado está disponível.", "Nenhuma correção do XML é necessária.", False, "MOC NF-e 4.00"),
    ("108", "Serviço paralisado momentaneamente", "SERVICO", "retConsStatServ", ["cStat", "xMotivo"], "O serviço da SEFAZ está temporariamente indisponível.", "Aguarde a normalização do serviço e tente novamente com intervalo adequado.", False, "MOC NF-e 4.00"),
    ("109", "Serviço paralisado sem previsão", "SERVICO", "retConsStatServ", ["cStat", "xMotivo"], "O serviço da SEFAZ está indisponível sem previsão informada.", "Aguarde o restabelecimento do serviço e preserve o XML original.", False, "MOC NF-e 4.00"),
    ("110", "Uso denegado", "DENEGACAO", "protNFe/infProt", ["cStat", "xMotivo", "chNFe", "nProt"], "A autorização foi denegada por irregularidade fiscal.", "Consulte a situação cadastral do emitente ou destinatário indicada no xMotivo; a numeração não deve ser reutilizada.", False, "MOC NF-e 4.00"),
    ("135", "Evento registrado e vinculado a NF-e", "EVENTO", "retEvento/infEvento", ["cStat", "xMotivo", "chNFe", "nProt"], "O evento foi registrado e associado à NF-e.", "Armazene o protocolo e atualize o status do evento.", False, "MOC NF-e 4.00"),
    ("137", "Nenhum documento localizado", "SERVICO", "retDistDFeInt", ["cStat", "xMotivo"], "A consulta não encontrou documentos disponíveis para distribuição.", "Confirme o NSU e consulte novamente conforme o intervalo permitido.", False, "MOC NF-e 4.00"),
    ("138", "Documento localizado", "SERVICO", "retDistDFeInt", ["cStat", "xMotivo", "NSU"], "A distribuição encontrou documento fiscal.", "Processe o documento retornado e atualize o último NSU conforme o protocolo.", False, "MOC NF-e 4.00"),
    ("150", "Autorizado o uso da NF-e, autorização fora de prazo", "AUTORIZACAO", "protNFe/infProt", ["cStat", "xMotivo", "chNFe", "nProt"], "A NF-e foi autorizada em processamento fora do prazo normal.", "Armazene o protocolo e não retransmita o documento autorizado.", False, "MOC NF-e 4.00"),
    ("151", "Cancelamento de NF-e homologado fora de prazo", "EVENTO", "retEvento/infEvento", ["cStat", "xMotivo", "chNFe", "nProt"], "O cancelamento foi homologado fora do prazo normal.", "Atualize o status do documento e mantenha o protocolo do evento.", False, "MOC NF-e 4.00"),
    ("301", "Uso denegado: irregularidade fiscal do emitente", "DENEGACAO", "protNFe/infProt", ["cStat", "xMotivo", "chNFe", "nProt"], "A inscrição estadual do emitente apresenta irregularidade impeditiva.", "Regularize o cadastro do emitente junto à SEFAZ antes de uma nova emissão.", False, "MOC NF-e 4.00"),
    ("302", "Uso denegado: irregularidade fiscal do destinatário", "DENEGACAO", "protNFe/infProt", ["cStat", "xMotivo", "chNFe", "nProt"], "A inscrição estadual do destinatário apresenta irregularidade impeditiva.", "Confirme os dados cadastrais do destinatário e solicite a regularização junto à SEFAZ.", False, "MOC NF-e 4.00"),
    ("303", "Uso denegado: destinatário não habilitado na UF", "DENEGACAO", "protNFe/infProt", ["cStat", "xMotivo", "chNFe", "nProt"], "O destinatário não está habilitado a operar como contribuinte na UF.", "Confirme a inscrição estadual e a habilitação do destinatário na UF.", False, "MOC NF-e 4.00"),
    ("539", "Duplicidade de NF-e com diferença na chave de acesso", "REJEICAO", "NFe/infNFe/ide", ["cStat", "xMotivo", "chNFe", "ide/cNF", "ide/nNF", "ide/serie"], "Já existe NF-e para o mesmo emitente, modelo, série e número com chave diferente.", "Consulte a chave já autorizada; corrija a numeração ou inutilize a faixa conforme a situação fiscal antes de retransmitir.", False, "MOC NF-e 4.00"),
    ("930", "Rejeição 930; consulte o xMotivo retornado pela SEFAZ", "REJEICAO", "", ["cStat", "xMotivo"], "O código cStat isolado não identifica a causa específica; a mensagem xMotivo é necessária.", "Use o xMotivo do retorno e a versão vigente do MOC/Nota Técnica para localizar a regra e os campos envolvidos.", False, "MOC NF-e 4.00"),
)


def init_sefaz_cstat_schema(db: Any) -> None:
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS sefaz_catalogo_cstat (
            cstat TEXT PRIMARY KEY,
            mensagem TEXT NOT NULL DEFAULT '',
            tipo_retorno TEXT NOT NULL DEFAULT 'REJEICAO',
            grupo_xml TEXT NOT NULL DEFAULT '',
            tags_envolvidas TEXT NOT NULL DEFAULT '[]',
            causa_raiz TEXT NOT NULL DEFAULT '',
            como_corrigir TEXT NOT NULL DEFAULT '',
            auto_fixavel INTEGER,
            origem_normativa TEXT NOT NULL DEFAULT '',
            source_hash TEXT NOT NULL DEFAULT '',
            atualizado_em REAL NOT NULL DEFAULT 0
        )
        """
    )
    db.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_sefaz_catalogo_tipo
        ON sefaz_catalogo_cstat(tipo_retorno, cstat)
        """
    )


def seed_sefaz_cstat(db: Any | None = None) -> int:
    """Cria o catálogo e insere códigos críticos sem sobrescrever dados existentes."""
    if db is None:
        with get_conn() as conn:
            init_sefaz_cstat_schema(conn)
            return _insert_seed_rows(conn)
    init_sefaz_cstat_schema(db)
    return _insert_seed_rows(db)


def _insert_seed_rows(db: Any) -> int:
    before = db.total_changes
    now = time.time()
    db.executemany(
        """
        INSERT OR IGNORE INTO sefaz_catalogo_cstat (
            cstat, mensagem, tipo_retorno, grupo_xml, tags_envolvidas,
            causa_raiz, como_corrigir, auto_fixavel, origem_normativa,
            atualizado_em
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                code,
                message,
                kind,
                group,
                json.dumps(tags, ensure_ascii=False),
                cause,
                correction,
                int(fixable),
                source,
                now,
            )
            for code, message, kind, group, tags, cause, correction, fixable, source in SEFAZ_CSTAT_SEED
        ],
    )
    return db.total_changes - before
