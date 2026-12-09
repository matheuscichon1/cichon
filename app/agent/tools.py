"""Registro de ferramentas determinísticas (Function Calling) para o Agente Fiscal.

Regras de segurança e determinismo:
- Nenhuma tool aceita SQL livre ou gera SQL dinâmico.
- `user_id` é sempre injetado pelo servidor a partir da sessão autenticada.
- Dígitos verificadores de CNPJ (14 dígitos) e Chave de Acesso (44 dígitos) são
  validados no código antes de qualquer consulta externa (BrasilAPI / SEFAZ).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
import io
import re
from typing import Any, Callable
import zipfile

from app.accounting import generate_accounting_package
from app.agent.attachments import extract_attachment_info
from app.agent.crossref_matrix import build_crossref_matrix
from app.agent.fiscal_audit import audit_invoice_xml, build_audit_response
from app.legal_knowledge import consultar_legislacao_ativa
from app.legislative_impacts import get_legislative_impacts, mark_legislative_impact_read
from app.agent.schemas import ToolResponse
from app.agent.sefaz_returns import INVOICE_ROOTS, RETURN_ROOTS, diagnose_return_xml, parse_xml_root
from app.agent.store import (
    get_a1_certificate_metadata,
    load_chat_attachments,
    load_chat_attachments_full,
    save_learned_document,
    search_learned_documents,
)
from app.agent.web_search import (
    fetch_brasilapi_rates,
    fetch_web_page_summary,
    search_web_sources,
)
from app.data.cavok_dictionary import search_cavok_fields, summarize_linked_fiscal_references
from app.data.fiscal_references import (
    get_iss_reference,
    get_mva_reference,
    resolve_difal,
    resolve_interstate_icms,
)
from app.auth.db import get_conn
from app.data.fiscal_tables import (
    search_cfop,
    search_ncm,
    search_nfse_services,
    search_reforma,
    search_uf_portals,
)
from app.agent.json_reader import analyze_fiscal_json, extract_inline_json
from app.error_catalog import ErrorCatalogEntry, lookup_error_candidates, lookup_error_code
from app.governance import profile_allows_tool, required_profile_for_tool
from app.gazettes import search_gazettes
from app.models import ParsedInvoice
from app.parsers import parse_invoice_xml
from app.samples import SAMPLES
from app.scrapers.faq_scraper import answer_fiscal_question, list_faqs
from app.scrapers.sefaz_scraper import list_technical_notes, run_sefaz_scraper
from app.storage import get_tax_period_summary, query_analyzed_notes, save_batch_report
from app.tax_legislation import get_uf_tax_rule, list_uf_tax_rules
from app.tax_reform import TAX_REFORM_NOTES
from app.validators import review_batch
from app.validators.common import (
    UF_IBGE_CODES,
    calculate_nfe_key_dv,
    digits_only,
    is_valid_cnpj,
)
from app.validators.external_apis import (
    lookup_cep_brasilapi,
    lookup_cnpj_brasilapi,
    lookup_municipio_ibge,
)

MAX_FILE_BYTES = 10 * 1024 * 1024


@dataclass
class ToolOutcome:
    """Saída determinística de uma tool com blocos visuais e sugestões."""

    ok: bool
    summary: str
    data: dict[str, Any]
    rich_blocks: list[dict[str, Any]]
    followups: list[str]
    llm_context: dict[str, Any] | None = None
    ui_blocks: list[dict[str, Any]] | None = None


@dataclass
class ToolContext:
    """Contexto confiável do servidor (nunca controlado pelo prompt da IA)."""

    user_id: int
    attachment_ids: list[str]
    external_content_seen: bool = False
    private_data_seen: bool = False
    access_profile: str = "CONSULTA"
    empresa_id: int | None = None
    tool_executions: list[dict[str, Any]] = field(default_factory=list)


EXTERNAL_CONTENT_TOOLS = {"search_web_fiscal", "read_web_page"}
PRIVATE_DATA_TOOLS = {
    "list_invoices",
    "get_tax_summary",
    "review_xml_attachments",
    "get_company_and_certificate_status",
    "learn_from_attachments",
    "search_learned_knowledge",
    "consultar_impactos_legislativos",
    "gerar_pacote_contabil",
    "preparar_manifestacao_destinatario",
    "manifestar_nfe",
    "auditar_xml_fiscal",
    "diagnosticar_rejeicao_sefaz",
    "diagnosticar_retorno_sefaz",
}


TOOL_STATUS_LABELS: dict[str, str] = {
    "list_invoices": "Consultando banco fiscal...",
    "get_tax_summary": "Calculando resumo de impostos...",
    "check_nfe_access_key": "Validando chave de acesso e consultando SEFAZ...",
    "lookup_cnpj": "Validando CNPJ e consultando BrasilAPI...",
    "lookup_cep_or_municipio": "Consultando localidade (CEP / IBGE)...",
    "review_xml_attachments": "Analisando e validando XML fiscal...",
    "search_fiscal_tables": "Consultando tabelas fiscais...",
    "lookup_fiscal_reference": "Verificando alíquota, vigência e base legal...",
    "lookup_cavok_dictionary": "Consultando campos e rotas CAVOK...",
    "simulate_tax_reform": "Simulando transição IBS/CBS (Reforma Tributária)...",
    "lookup_error_or_faq": "Consultando catálogo de rejeições SEFAZ...",
    "get_legislation_and_technical_notes": "Consultando legislação estadual e Notas Técnicas SEFAZ...",
    "suggest_fiscal_codes": "Sugerindo códigos NCM, CFOP e cClassTrib...",
    "get_company_and_certificate_status": "Verificando empresas e Certificado Digital A1...",
    "search_web_fiscal": "Pesquisando portais oficiais e referências tributárias na web...",
    "crossref_fiscal_matrix": "Cruzando Dicionário de Dados, Regras de Negócio, SEFAZ e MOC...",
    "read_web_page": "Lendo conteúdo da página web...",
    "get_economic_rates": "Consultando taxas oficiais (Selic, CDI, IPCA) na BrasilAPI...",
    "learn_from_attachments": "Lendo e assimilando conteúdo dos anexos...",
    "read_fiscal_json": "Lendo e analisando JSON fiscal...",
    "search_learned_knowledge": "Consultando documentos e regras aprendidas...",
    "gerar_pacote_contabil": "Gerando pacote contábil ZIP e planilha XLSX...",
    "preparar_manifestacao_destinatario": "Preparando confirmação de manifestação...",
    "manifestar_nfe": "Executando manifestação na SEFAZ...",
    "auditar_xml_fiscal": "Auditando estrutura e conformidade fiscal do XML...",
    "diagnosticar_rejeicao_sefaz": "Diagnosticando rejeição SEFAZ e regra aplicável...",
    "diagnosticar_retorno_sefaz": "Diagnosticando XML de retorno da SEFAZ...",
    "consultar_legislacao_ativa": "Consultando dispositivos legais vigentes na base fiscal...",
    "consultar_impactos_legislativos": "Analisando impactos legislativos no perfil da empresa...",
}

# Schemas JSON compatíveis com Gemini Function Calling (functionDeclarations)
TOOL_DECLARATIONS: list[dict[str, Any]] = [
    {
        "name": "list_invoices",
        "description": (
            "Lista notas fiscais já analisadas/importadas do usuário autenticado, com filtros "
            "por período em dias, status (Aprovada, Atenção, Rejeitada), tipo de documento, CFOP, CNPJ ou chave."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "days": {"type": "integer", "description": "Filtrar últimos N dias (ex: 7, 30)."},
                "status": {"type": "string", "description": "Status: Aprovada, Atenção ou Rejeitada."},
                "doc_type": {"type": "string", "description": "Tipo: nfe, nfse ou nfse_nacional."},
                "cfop": {"type": "string", "description": "Código CFOP (4 dígitos, ex: 5102)."},
                "cnpj": {"type": "string", "description": "CNPJ do emitente ou destinatário (14 dígitos)."},
                "limit": {"type": "integer", "description": "Máximo de resultados (1 a 50)."},
            },
        },
    },
    {
        "name": "get_tax_summary",
        "description": (
            "Calcula o resumo consolidado de notas e impostos (ICMS, ICMS-ST, IPI, PIS, COFINS, ISS, "
            "valor total e carga tributária efetiva) do usuário autenticado para um período."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "days": {"type": "integer", "description": "Janela em dias (padrão 30 para resumo do mês)."},
            },
        },
    },
    {
        "name": "check_nfe_access_key",
        "description": (
            "Valida uma Chave de Acesso de NF-e/NFC-e (44 dígitos, dígito verificador módulo 11), "
            "decodifica UF, ano/mês, CNPJ, modelo, série e número, verifica se a nota consta no histórico "
            "e retorna a situação e portal SEFAZ oficial."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "access_key": {"type": "string", "description": "Chave de acesso com 44 dígitos numéricos."},
            },
            "required": ["access_key"],
        },
    },
    {
        "name": "lookup_cnpj",
        "description": (
            "Valida os dígitos verificadores de um CNPJ (14 dígitos) e consulta dados cadastrais "
            "(razão social, situação cadastral, UF, município, CNAE) na BrasilAPI."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "cnpj": {"type": "string", "description": "CNPJ com 14 dígitos (com ou sem pontuação)."},
            },
            "required": ["cnpj"],
        },
    },
    {
        "name": "lookup_cep_or_municipio",
        "description": "Consulta endereço por CEP (8 dígitos) ou município por código IBGE (7 dígitos).",
        "parameters": {
            "type": "object",
            "properties": {
                "cep": {"type": "string", "description": "CEP com 8 dígitos."},
                "codigo_ibge": {"type": "string", "description": "Código IBGE do município com 7 dígitos."},
            },
        },
    },
    {
        "name": "review_xml_attachments",
        "description": (
            "Executa revisão estrutural, fiscal, cadastral, matemática e auditoria tributária nos arquivos "
            "XML/ZIP anexados à conversa ou em um XML de exemplo embutido (nfe_valida, nfe_erros, nfce, nfse, todos)."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "sample_id": {
                    "type": "string",
                    "description": "Opcional: identificador de exemplo (nfe_valida, nfe_erros, nfce, nfse, todos).",
                },
            },
        },
    },
    {
        "name": "search_fiscal_tables",
        "description": (
            "Consulta tabelas fiscais determinísticas: CFOP, NCM, Reforma Tributária (cIndOp/cClassTrib/CST), "
            "Serviços NFS-e (LC 116 + NBS) ou portais SEFAZ/CCC das 27 UFs."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "table": {
                    "type": "string",
                    "enum": ["cfop", "ncm", "reforma", "nfse_services", "uf_portals"],
                    "description": "Nome da tabela fiscal a consultar.",
                },
                "query": {"type": "string", "description": "Código ou termo de busca."},
                "filter": {"type": "string", "description": "Filtro opcional (ENTRADA/SAIDA para CFOP, CST para reforma)."},
            },
            "required": ["table"],
        },
    },
    {
        "name": "lookup_fiscal_reference",
        "description": (
            "Consulta determinística de ICMS interestadual/interno e DIFAL, MVA por NCM/CEST/UF ou ISS municipal. "
            "Sempre informa vigência, base legal e status pendente quando faltar legislação estadual/municipal; "
            "não estima alíquota local ausente."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "dataset": {"type": "string", "enum": ["icms", "mva", "iss"]},
                "origin_uf": {"type": "string", "description": "UF de origem (ICMS/MVA)."},
                "destination_uf": {"type": "string", "description": "UF de destino (ICMS/MVA)."},
                "imported_qualifying_goods": {
                    "type": "boolean",
                    "description": "True somente quando já confirmado que o bem se enquadra na Resolução do Senado nº 13/2012.",
                },
                "difal_requested": {"type": "boolean"},
                "final_consumer": {"type": "boolean"},
                "recipient_is_icms_taxpayer": {"type": "boolean"},
                "ncm": {"type": "string", "description": "NCM com 8 dígitos."},
                "cest": {"type": "string", "description": "CEST com 7 dígitos, se aplicável."},
                "municipality_code": {"type": "string", "description": "Código IBGE municipal com 7 dígitos."},
                "service_code": {"type": "string", "description": "Item de serviço LC 116, por exemplo 01.01."},
                "as_of": {"type": "string", "description": "Data de referência YYYY-MM-DD; padrão: data atual."},
            },
            "required": ["dataset"],
        },
    },
    {
        "name": "lookup_cavok_dictionary",
        "description": (
            "Consulta o dicionário local CAVOK por rota /cvk, módulo, nome exato do campo ou termo. "
            "Retorna nome, rótulo, tabela relacionada, formato validável e referências fiscais carregadas; "
            "não acessa nem altera o sistema CAVOK."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "route": {"type": "string", "description": "Rota documental exata, por exemplo /cvk/contabil/nfe/."},
                "module": {"type": "string", "description": "Módulo do dicionário: SUPRIMENTOS, COMERCIAL, FINANCEIRO ou CONFIGURAÇÕES."},
                "field_name": {"type": "string", "description": "Nome interno exato do campo, por exemplo iss_aliquota."},
                "query": {"type": "string", "description": "Termo de busca em nomes, rótulos, rotas ou tabelas."},
                "limit": {"type": "integer", "description": "Máximo de campos retornados (1 a 100)."},
            },
        },
    },
    {
        "name": "simulate_tax_reform",
        "description": (
            "Simula o cronograma da Reforma Tributária (IBS, CBS e Split Payment de 2026 a 2033) "
            "a partir de um valor base em reais ou da última nota/anexo XML."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "base_value": {"type": "number", "description": "Valor base da operação em reais (R$)."},
            },
        },
    },
    {
        "name": "lookup_error_or_faq",
        "description": (
            "Explica códigos de rejeição de NF-e (modelo 55), NFC-e (modelo 65), CT-e OS (modelo 67) "
            "e NFS-e Nacional/DPS (E####) com base no catálogo oficial de erros e regras de negócio "
            "(campos XML, ponto de verificação, vigência e correção). Informe o modelo quando conhecido."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Código de erro (ex.: 539, 1037, 280, E1200) ou dúvida fiscal."},
                "document_model": {
                    "type": "string",
                    "enum": ["NF-e", "NFC-e", "NFS-e/DPS", "CT-e OS"],
                    "description": "Modelo documental do código, quando conhecido.",
                },
            },
            "required": ["query"],
        },
    },
    {
        "name": "get_legislation_and_technical_notes",
        "description": (
            "Consulta alíquotas e regras de ICMS/DIFAL por UF, Notas Técnicas da SEFAZ/IBS-CBS, "
            "Diários Oficiais (DOE/DOM) e permite sincronizar notas técnicas."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "uf": {"type": "string", "description": "Sigla da UF (ex: SP, RJ, MG, PR)."},
                "category": {"type": "string", "description": "Categoria NT: ALL, SEFAZ, REFORMA, IBS_CBS."},
                "query": {"type": "string", "description": "Filtro de busca textual."},
                "sync_live": {"type": "boolean", "description": "Se true, executa sincronização com portal SEFAZ."},
            },
        },
    },
    {
        "name": "consultar_legislacao_ativa",
        "description": (
            "Consulta dispositivos jurídicos vigentes na base local, incluindo normas federais, "
            "Convênios ICMS do CONFAZ, RICMS e decretos estaduais ingeridos. Filtra por UF explícita "
            "ou pelo perfil tributário da empresa. Sempre aplique a data de referência e cite norma, "
            "dispositivo e vigência; não suponha conteúdo ausente da base."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "consulta": {"type": "string", "description": "Pergunta, artigo, código ou tema jurídico."},
                "esfera": {"type": "string", "enum": ["FEDERAL", "NACIONAL", "ESTADUAL"]},
                "uf": {"type": "string", "description": "UF para filtrar normas estaduais."},
                "data_referencia": {"type": "string", "description": "Data de vigência YYYY-MM-DD; padrão: hoje."},
            },
            "required": ["consulta"],
        },
    },
    {
        "name": "consultar_impactos_legislativos",
        "description": (
            "Lista os impactos de normas legislativas nas empresas do usuário autenticado. "
            "Pode marcar um impacto específico como lido usando marcar_lido_id."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "apenas_nao_lidos": {
                    "type": "boolean",
                    "description": "Quando true, retorna somente alertas ainda não lidos.",
                },
                "marcar_lido_id": {
                    "type": "integer",
                    "description": "ID do impacto a marcar como lido, se solicitado pelo usuário.",
                },
            },
        },
    },
    {
        "name": "suggest_fiscal_codes",
        "description": "Sugere NCM, CFOP, código LC 116 (NFS-e) e cClassTrib a partir da descrição de um produto ou serviço.",
        "parameters": {
            "type": "object",
            "properties": {
                "description": {"type": "string", "description": "Descrição do produto ou serviço."},
            },
            "required": ["description"],
        },
    },
    {
        "name": "get_company_and_certificate_status",
        "description": (
            "Lista empresas (Multi-CNPJ) cadastradas pelo usuário autenticado e verifica o status "
            "do Certificado Digital A1 (sem expor chaves privadas ou senhas)."
        ),
        "parameters": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "crossref_fiscal_matrix",
        "description": (
            "Cruza automaticamente 4 eixos para um tema, tag XML, campo ERP ou código cStat: "
            "1) Dicionário de Dados do ERP, 2) Regras de Negócio e Legislação Ativa, "
            "3) Regras da SEFAZ (catálogo de erros/rejeições) e 4) MOC / Busca Web Ampla."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Tema fiscal, tag XML, campo do ERP ou código cStat."},
                "include_web": {"type": "boolean", "description": "Se true (padrão), inclui busca web ampla e MOC."},
                "limit": {"type": "integer", "description": "Máximo de itens por eixo (padrão 5)."},
            },
            "required": ["query"],
        },
    },
    {
        "name": "search_web_fiscal",
        "description": (
            "Pesquisa na web em tempo real exclusivamente em sites voltados à consulta tributária e legislação fiscal "
            "brasileira (portais .gov.br, SEFAZ, CONFAZ, Receita Federal, Planalto, SPED e portais contábeis/tributários "
            "especializados), excluindo Wikipédia e sites de notícias."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Termo ou pergunta tributária/fiscal para pesquisa."},
                "fiscal_context": {
                    "type": "boolean",
                    "description": "Se true (padrão), direciona a consulta para portais tributários e legislação fiscal brasileira.",
                },
            },
            "required": ["query"],
        },
    },
    {
        "name": "read_web_page",
        "description": (
            "Lê e extrai os principais trechos textuais de uma página web pública (ex.: portal gov.br, "
            "Nota Técnica ou artigo) a partir da URL informada."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "URL pública completa (http:// ou https://)."},
            },
            "required": ["url"],
        },
    },
    {
        "name": "get_economic_rates",
        "description": "Consulta taxas econômicas oficiais vigentes no Brasil (Selic, CDI, IPCA) via BrasilAPI.",
        "parameters": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "read_fiscal_json",
        "description": (
            "Lê e analisa payloads JSON fiscais (NF-e, NFS-e Nacional/DPS e CT-e OS no padrão Focus NFe), "
            "extraindo campos, tributação e salvando na base de conhecimento."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "json_text": {"type": "string", "description": "Conteúdo JSON colado na mensagem ou anexo."},
            },
            "required": ["json_text"],
        },
    },
    {
        "name": "learn_from_attachments",
        "description": (
            "Extrai conteúdo de anexos multi-formato (PDF, DOCX, XLSX, CSV, JSON, TXT, MD, XML, imagens) "
            "enviados no chat e salva na memória de conhecimento do usuário para futuras consultas."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "note": {"type": "string", "description": "Contexto ou instrução informada pelo usuário sobre o arquivo."},
            },
        },
    },
    {
        "name": "search_learned_knowledge",
        "description": "Busca nos documentos, manuais, planilhas e anotações previamente ensinados pelo usuário.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Termo ou assunto a buscar na memória aprendida."},
            },
        },
    },
    {
        "name": "gerar_pacote_contabil",
        "description": "Gera pacote contábil com XMLs autorizados, planilha XLSX conciliada por CFOP/CST e arquivo ZIP.",
        "parameters": {
            "type": "object",
            "properties": {
                "data_inicio": {"type": "string", "description": "Data inicial no formato YYYY-MM-DD."},
                "data_fim": {"type": "string", "description": "Data final no formato YYYY-MM-DD."},
                "tipo": {"type": "string", "enum": ["todos", "entrada", "saida"], "description": "Tipo das notas."},
            },
            "required": ["data_inicio", "data_fim"],
        },
    },
    {
        "name": "preparar_manifestacao_destinatario",
        "description": "Prepara uma confirmação explícita antes de enviar manifestação irreversível à SEFAZ.",
        "parameters": {
            "type": "object",
            "properties": {
                "chave_acesso": {"type": "string", "description": "Chave de acesso da NF-e com 44 dígitos."},
                "codigo_evento": {"type": "string", "enum": ["210210", "210200", "210220"], "description": "210210 Ciência, 210200 Confirmação ou 210220 Desconhecimento."},
            },
            "required": ["chave_acesso", "codigo_evento"],
        },
    },
    {
        "name": "manifestar_nfe",
        "description": "Executa a manifestação na SEFAZ somente após confirmação explícita do usuário.",
        "parameters": {
            "type": "object",
            "properties": {
                "chave_acesso": {"type": "string", "description": "Chave de acesso com 44 dígitos."},
                "codigo_evento": {"type": "string", "enum": ["210210", "210200", "210220"]},
            },
            "required": ["chave_acesso", "codigo_evento"],
        },
    },
    {
        "name": "auditar_xml_fiscal",
        "description": "Audita XML ou ZIP anexado, incluindo estrutura, totais, CFOP/CST, NCM e grupos da Reforma Tributária.",
        "parameters": {
            "type": "object",
            "properties": {
                "sample_id": {"type": "string", "description": "Opcional: nfe_valida, nfe_erros ou nfse."},
            },
        },
    },
    {
        "name": "diagnosticar_rejeicao_sefaz",
        "description": (
            "Diagnostica código cStat ou erro fiscal no catálogo oficial (NF-e 55, NFC-e 65, CT-e OS 67 e NFS-e/DPS), "
            "apontando regra de negócio, tags/campos XML a conferir, local no sistema, vigência e correção."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "codigo_cstat": {"type": "string", "description": "Código cStat ou E#### da rejeição (ex.: 539, 1037, 280, E1200)."},
                "mensagem_erro": {"type": "string", "description": "Texto ou contexto da rejeição SEFAZ/NFS-e."},
                "document_model": {
                    "type": "string",
                    "enum": ["NF-e", "NFC-e", "NFS-e/DPS", "CT-e OS"],
                    "description": "Modelo documental, quando conhecido.",
                },
            },
            "required": ["codigo_cstat", "mensagem_erro"],
        },
    },
    {
        "name": "diagnosticar_retorno_sefaz",
        "description": (
            "Analisa XMLs de retorno SEFAZ (retEnviNFe, retConsReciNFe, retEvento, "
            "retInutNFe ou retDistDFeInt), cruza cStat com o catálogo oficial e orienta a correção."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "xml_content": {
                    "type": "string",
                    "description": "XML de retorno colado no chat; opcional quando houver anexo XML/ZIP.",
                },
            },
        },
    },
]


def _format_currency(value: float | int | None) -> str:
    val = float(value or 0.0)
    formatted = f"{val:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {formatted}"


def _status_badge_label(status: str) -> str:
    s = (status or "").lower()
    if s in {"aprovada", "autorizada"}:
        return "Autorizada" if s == "autorizada" else "Aprovada"
    if s in {"atencao", "atenção", "aprovada_com_alertas", "pendente"}:
        return "Pendente" if s == "pendente" else "Atenção"
    if s == "cancelada":
        return "Cancelada"
    return "Rejeitada"


def _tool_gerar_pacote_contabil(args: dict[str, Any], ctx: ToolContext) -> ToolOutcome:
    data_inicio = str(args.get("data_inicio") or "").strip()
    data_fim = str(args.get("data_fim") or "").strip()
    tipo = str(args.get("tipo") or "todos").strip().lower()
    try:
        package = generate_accounting_package(ctx.user_id, data_inicio, data_fim, tipo)
    except ValueError as exc:
        return ToolOutcome(
            ok=False,
            summary=str(exc),
            data={"error": "PERIODO_INVALIDO"},
            rich_blocks=[{"type": "alert", "title": "Período inválido", "data": {"level": "error", "message": str(exc)}}],
            followups=["Gerar pacote contábil do mês atual"],
        )
    return ToolOutcome(
        ok=True,
        summary=f"Pacote contábil gerado com {package['documents']} documento(s).",
        data={"documents": package["documents"]},
        rich_blocks=[{
            "type": "file_download",
            "title": str(package["title"]),
            "data": {
                "file_size": package["file_size"],
                "download_url": package["download_url"],
                "xlsx_url": package["xlsx_url"],
            },
        }],
        followups=["Listar notas do período", "Gerar novo pacote contábil"],
    )


def _tool_preparar_manifestacao_destinatario(args: dict[str, Any], ctx: ToolContext) -> ToolOutcome:
    key = digits_only(str(args.get("chave_acesso") or ""))
    event = str(args.get("codigo_evento") or "").strip()
    event_names = {"210210": "Ciência da Operação", "210200": "Confirmação da Operação", "210220": "Desconhecimento da Operação"}
    if len(key) != 44 or event not in event_names:
        return ToolOutcome(
            ok=False,
            summary="Informe uma chave de 44 dígitos e um evento válido.",
            data={"error": "MANIFESTACAO_INVALIDA"},
            rich_blocks=[],
            followups=["Validar chave de acesso"],
        )
    confirm_query = f"confirmar manifestação {event} da chave {key}"
    return ToolOutcome(
        ok=True,
        summary=f"Confirmação solicitada para {event_names[event]}.",
        data={"chave_acesso": key, "codigo_evento": event, "irreversible": True},
        rich_blocks=[{
            "type": "action_confirm",
            "title": f"{event_names[event]} — confirmação obrigatória",
            "data": {
                "title": f"{event_names[event]}",
                "description": f"Chave: {key}. Esta ação envia um evento oficial à SEFAZ e não pode ser desfeita.",
                "severity": "danger",
                "confirm_label": "Confirmar envio",
                "confirm_query": confirm_query,
                "cancel_label": "Cancelar",
            },
        }],
        followups=["Cancelar", "Validar chave de acesso"],
    )


def _tool_manifestar_nfe(args: dict[str, Any], ctx: ToolContext) -> ToolOutcome:
    key = digits_only(str(args.get("chave_acesso") or ""))
    event = str(args.get("codigo_evento") or "").strip()
    if len(key) != 44 or event not in {"210210", "210200", "210220"}:
        return ToolOutcome(
            ok=False,
            summary="Manifestação não enviada: chave ou evento inválido.",
            data={"error": "MANIFESTACAO_INVALIDA"},
            rich_blocks=[],
            followups=[],
        )
    certificate = get_a1_certificate_metadata(ctx.user_id)
    if not certificate.get("configured"):
        return ToolOutcome(
            ok=False,
            summary="Manifestação bloqueada: configure o Certificado Digital A1 antes do envio à SEFAZ.",
            data={"error": "CERTIFICADO_A1_NAO_CONFIGURADO", "chave_acesso": key, "codigo_evento": event},
            rich_blocks=[{
                "type": "alert",
                "title": "Envio bloqueado",
                "data": {"level": "warning", "message": "Nenhum Certificado Digital A1 está configurado para esta conta."},
            }],
            followups=["Abrir configurações", "Validar chave de acesso"],
        )
    return ToolOutcome(
        ok=False,
        summary="Manifestação confirmada pelo usuário, mas o conector SEFAZ homologado ainda não está ativo.",
        data={"error": "SEFAZ_CONNECTOR_NOT_CONFIGURED", "chave_acesso": key, "codigo_evento": event},
        rich_blocks=[{
            "type": "alert",
            "title": "Conector SEFAZ não configurado",
            "data": {"level": "error", "message": "O usuário confirmou a ação, mas o envio oficial não foi executado nesta versão."},
        }],
        followups=["Validar chave de acesso", "Abrir configurações"],
    )


def _tool_list_invoices(args: dict[str, Any], ctx: ToolContext) -> ToolOutcome:
    days = args.get("days")
    status = args.get("status")
    doc_type = args.get("doc_type")
    cfop = args.get("cfop")
    cnpj = args.get("cnpj")
    limit = int(args.get("limit") or 20)

    if cnpj:
        cnpj_digits = digits_only(str(cnpj))
        if len(cnpj_digits) == 14 and not is_valid_cnpj(cnpj_digits):
            return ToolOutcome(
                ok=False,
                summary=f"CNPJ '{cnpj}' possui dígito verificador inválido.",
                data={"error": "CNPJ_INVALIDO", "cnpj": cnpj},
                rich_blocks=[
                    {
                        "type": "alert",
                        "title": "CNPJ inválido",
                        "data": {"level": "error", "message": f"O CNPJ {cnpj} falhou na validação de dígitos verificadores."},
                    }
                ],
                followups=["Listar notas emitidas nos últimos 7 dias", "Consultar dados cadastrais de um CNPJ"],
            )

    items = query_analyzed_notes(
        ctx.user_id,
        days=int(days) if days is not None else None,
        status=str(status) if status else None,
        doc_type=str(doc_type) if doc_type else None,
        cfop=str(cfop) if cfop else None,
        cnpj=str(cnpj) if cnpj else None,
        limit=limit,
    )

    if not items:
        return ToolOutcome(
            ok=True,
            summary="Nenhuma nota fiscal encontrada para os filtros informados.",
            data={"total": 0, "items": []},
            rich_blocks=[
                {
                    "type": "alert",
                    "title": "Nenhuma nota encontrada",
                    "data": {
                        "level": "info",
                        "message": "Não há notas analisadas com esses critérios. Você pode anexar um XML na barra inferior ou testar uma nota de exemplo.",
                    },
                }
            ],
            followups=[
                "Revisar nota fiscal de exemplo (NF-e)",
                "Resumo de impostos do mês",
            ],
        )

    total_val = sum(
        (Decimal(str(i.get("valor_total") or "0")) for i in items),
        start=Decimal("0"),
    ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    approved = sum(1 for i in items if i.get("status") == "Aprovada")
    rejected = sum(1 for i in items if i.get("status") == "Rejeitada")
    warnings = sum(1 for i in items if i.get("status") == "Atenção")

    rows = [
        {
            "numero": item.get("numero") or "-",
            "tipo": str(item.get("doc_type") or "").upper(),
            "emitente": item.get("emitente_nome") or item.get("emitente_cnpj") or item.get("filename"),
            "cfop": item.get("cfop_principal") or "-",
            "valor": _format_currency(item.get("valor_total")),
            "status": item.get("status") or "Aprovada",
            "erros": int(item.get("errors_count") or 0),
            "row_actions": (
                [{
                    "label": "DANFE",
                    "icon": "file-text",
                    "action_type": "download_url",
                    "payload": f"/api/accounting/danfe/{item.get('chave_acesso')}",
                }]
                if item.get("chave_acesso")
                else []
            ),
        }
        for item in items
    ]

    rich_blocks = [
        {
            "type": "kpi_grid",
            "title": "Panorama das Notas Consultadas",
            "data": {
                "cards": [
                    {"label": "Notas Listadas", "value": str(len(items)), "tone": "neutral"},
                    {"label": "Aprovadas", "value": str(approved), "tone": "success"},
                    {"label": "Com Alertas", "value": str(warnings), "tone": "warning"},
                    {"label": "Rejeitadas", "value": str(rejected), "tone": "danger"},
                    {"label": "Valor Total", "value": _format_currency(total_val), "tone": "accent"},
                ]
            },
        },
        {
            "type": "table",
            "title": "Documentos Fiscais",
            "data": {
                "columns": [
                    {"key": "numero", "label": "Número"},
                    {"key": "tipo", "label": "Tipo"},
                    {"key": "emitente", "label": "Emitente / Arquivo"},
                    {"key": "cfop", "label": "CFOP"},
                    {"key": "valor", "label": "Valor"},
                    {"key": "status", "label": "Status", "badge": True},
                    {"key": "erros", "label": "Erros"},
                ],
                "rows": rows,
            },
        },
    ]

    return ToolOutcome(
        ok=True,
        summary=f"Encontradas {len(items)} nota(s) totalizando {_format_currency(total_val)}.",
        data={"total": len(items), "total_value": round(total_val, 2), "items": items},
        rich_blocks=rich_blocks,
        followups=[
            "Resumo de impostos do mês",
            "Simular impacto da Reforma Tributária (IBS/CBS)",
            "Listar apenas notas rejeitadas",
        ],
    )


def _tool_get_tax_summary(args: dict[str, Any], ctx: ToolContext) -> ToolOutcome:
    days = int(args.get("days") or 30)
    summary = get_tax_period_summary(ctx.user_id, days=days)

    rich_blocks = [
        {
            "type": "kpi_grid",
            "title": f"Resumo Tributário — Últimos {days} dias",
            "data": {
                "cards": [
                    {"label": "Notas Analisadas", "value": str(summary["total_notes"]), "tone": "neutral"},
                    {"label": "Volume Total", "value": _format_currency(summary["total_value"]), "tone": "accent"},
                    {"label": "Total de Tributos", "value": _format_currency(summary["total_taxes"]), "tone": "warning"},
                    {"label": "Carga Efetiva", "value": f"{summary['effective_tax_rate_pct']:.2f}%", "tone": "info"},
                ]
            },
        },
        {
            "type": "table",
            "title": "Detalhamento por Tributo",
            "data": {
                "columns": [
                    {"key": "tributo", "label": "Tributo"},
                    {"key": "valor", "label": "Valor Apurado"},
                ],
                "rows": [
                    {"tributo": "ICMS", "valor": _format_currency(summary["icms"])},
                    {"tributo": "ICMS-ST", "valor": _format_currency(summary["icms_st"])},
                    {"tributo": "IPI", "valor": _format_currency(summary["ipi"])},
                    {"tributo": "PIS", "valor": _format_currency(summary["pis"])},
                    {"tributo": "COFINS", "valor": _format_currency(summary["cofins"])},
                    {"tributo": "ISS", "valor": _format_currency(summary["iss"])},
                ],
            },
        },
        {
            "type": "chart",
            "title": "Comparativo de Tributos",
            "data": {
                "chart_type": "bar",
                "labels": ["ICMS", "ICMS-ST", "IPI", "PIS", "COFINS", "ISS"],
                "datasets": [{
                    "label": "Valor Apurado",
                    "values": [
                        float(summary["icms"]),
                        float(summary["icms_st"]),
                        float(summary["ipi"]),
                        float(summary["pis"]),
                        float(summary["cofins"]),
                        float(summary["iss"]),
                    ],
                    "variant": "primary",
                }],
            },
        },
    ]

    return ToolOutcome(
        ok=True,
        summary=f"Resumo de {days} dias: {summary['total_notes']} notas, total {_format_currency(summary['total_value'])}.",
        data=summary,
        rich_blocks=rich_blocks,
        followups=[
            "Listar notas emitidas nos últimos 7 dias",
            "Simular transição IBS/CBS sobre esse faturamento",
            "Ver Notas Técnicas recentes da SEFAZ",
        ],
    )


def _tool_check_nfe_access_key(args: dict[str, Any], ctx: ToolContext) -> ToolOutcome:
    raw_key = str(args.get("access_key") or "")
    key = digits_only(raw_key)

    if len(key) != 44:
        return ToolOutcome(
            ok=False,
            summary=f"Chave de acesso inválida: esperado 44 dígitos, recebido {len(key)}.",
            data={"valid": False, "reason": "LENGTH_INVALID", "digits_found": len(key)},
            rich_blocks=[
                {
                    "type": "alert",
                    "title": "Chave de Acesso inválida",
                    "data": {
                        "level": "error",
                        "message": f"A chave informada possui {len(key)} dígitos. Uma chave de NF-e/NFC-e deve ter exatamente 44 dígitos numéricos.",
                    },
                }
            ],
            followups=["Explicar erro CHAVE_INVALIDA", "Revisar nota fiscal de exemplo (NF-e)"],
        )

    expected_dv = calculate_nfe_key_dv(key[:43])
    if key[43] != expected_dv:
        return ToolOutcome(
            ok=False,
            summary=f"Dígito verificador da chave inválido (esperado {expected_dv}, informado {key[43]}).",
            data={"valid": False, "reason": "DV_INVALID", "expected_dv": expected_dv, "actual_dv": key[43]},
            rich_blocks=[
                {
                    "type": "alert",
                    "title": "Dígito verificador incorreto (Módulo 11)",
                    "data": {
                        "level": "error",
                        "message": f"Chave {key}: o 44º dígito deveria ser {expected_dv}, mas foi informado {key[43]}. Nenhuma chamada externa foi realizada.",
                    },
                }
            ],
            followups=["Explicar erro CHAVE_INVALIDA", "Listar notas emitidas nos últimos 7 dias"],
        )

    c_uf = key[0:2]
    uf = UF_IBGE_CODES.get(c_uf, "Desconhecida")
    aamm = f"20{key[2:4]}-{key[4:6]}"
    cnpj_emit = key[6:20]
    cnpj_ok = is_valid_cnpj(cnpj_emit)
    modelo = key[20:22]
    modelo_desc = "NF-e (55)" if modelo == "55" else ("NFC-e (65)" if modelo == "65" else f"Modelo {modelo}")
    serie = str(int(key[22:25]))
    numero = str(int(key[25:34]))
    tp_emis = key[34]

    local_matches = query_analyzed_notes(ctx.user_id, access_key=key, limit=1)
    cert_meta = get_a1_certificate_metadata(ctx.user_id)
    portals = search_uf_portals(uf) if uf != "Desconhecida" else []
    portal_url = portals[0]["sefaz_url"] if portals else "https://www.nfe.fazenda.gov.br/portal/principal.aspx"

    if local_matches:
        note = local_matches[0]
        if note.get("has_protocol"):
            sefaz_status = "Autorizada"
        elif note.get("status") == "Rejeitada":
            sefaz_status = "Rejeitada"
        else:
            sefaz_status = "Pendente"
    else:
        sefaz_status = "Pendente"

    badges = [
        {"label": sefaz_status, "tone": "success" if sefaz_status == "Autorizada" else ("danger" if sefaz_status == "Rejeitada" else "warning")},
        {"label": f"DV Módulo 11: Válido ({expected_dv})", "tone": "info"},
        {"label": f"CNPJ Emitente: {'Válido' if cnpj_ok else 'Inválido'}", "tone": "success" if cnpj_ok else "danger"},
        {"label": "Certificado A1: Configurado" if cert_meta.get("configured") else "Certificado A1: Não configurado", "tone": "info" if cert_meta.get("configured") else "neutral"},
    ]

    rich_blocks = [
        {"type": "badges", "title": "Validação da Chave de Acesso", "data": {"items": badges}},
        {
            "type": "table",
            "title": "Metadados Extraídos da Chave (44 dígitos)",
            "data": {
                "columns": [
                    {"key": "campo", "label": "Campo"},
                    {"key": "valor", "label": "Valor Decodificado"},
                ],
                "rows": [
                    {"campo": "UF / Portal SEFAZ", "valor": f"{uf} ({c_uf}) — {portal_url}"},
                    {"campo": "Modelo / Emissão", "valor": f"{modelo_desc} • Competência {aamm} • tpEmis={tp_emis}"},
                    {"campo": "Série / Número", "valor": f"Série {serie} • Nº {numero}"},
                    {"campo": "CNPJ Emitente", "valor": cnpj_emit},
                    {"campo": "Situação Local / SEFAZ", "valor": sefaz_status},
                ],
            },
        },
    ]

    return ToolOutcome(
        ok=True,
        summary=f"Chave válida ({modelo_desc}, nº {numero}, UF {uf}, CNPJ {cnpj_emit}). Situação: {sefaz_status}.",
        data={
            "valid": True,
            "access_key": key,
            "uf": uf,
            "competencia": aamm,
            "cnpj_emitente": cnpj_emit,
            "cnpj_valido": cnpj_ok,
            "modelo": modelo_desc,
            "serie": serie,
            "numero": numero,
            "sefaz_status": sefaz_status,
            "portal_sefaz": portal_url,
            "a1_configured": bool(cert_meta.get("configured")),
            "local_note": local_matches[0] if local_matches else None,
        },
        rich_blocks=rich_blocks,
        followups=[
            f"Consultar CNPJ {cnpj_emit}",
            f"Ver regras de ICMS em {uf}" if uf != "Desconhecida" else "Ver legislação estadual",
            "Configurar Certificado A1" if not cert_meta.get("configured") else "Listar notas emitidas nos últimos 7 dias",
        ],
    )


def _tool_lookup_cnpj(args: dict[str, Any], _ctx: ToolContext) -> ToolOutcome:
    raw = str(args.get("cnpj") or "")
    digits = digits_only(raw)

    if len(digits) != 14 or not is_valid_cnpj(digits):
        return ToolOutcome(
            ok=False,
            summary=f"CNPJ '{raw}' inválido: verifique os 14 dígitos e os dígitos verificadores.",
            data={"valid": False, "cnpj": digits},
            rich_blocks=[
                {
                    "type": "alert",
                    "title": "CNPJ inválido (validação local)",
                    "data": {
                        "level": "error",
                        "message": f"O CNPJ '{raw}' não passou na validação de 14 dígitos / dígitos verificadores. Nenhuma consulta externa foi feita.",
                    },
                }
            ],
            followups=["Explicar erro CNPJ_INVALIDO", "Listar empresas cadastradas"],
        )

    data = lookup_cnpj_brasilapi(digits)
    if data is None:
        return ToolOutcome(
            ok=False,
            summary=f"CNPJ {digits} tem dígitos verificadores válidos, mas não foi encontrado na BrasilAPI ou o serviço está indisponível.",
            data={"valid": True, "found": False, "cnpj": digits},
            rich_blocks=[
                {
                    "type": "alert",
                    "title": "Consulta externa indisponível",
                    "data": {
                        "level": "warning",
                        "message": f"CNPJ {digits} é matematicamente válido, porém a BrasilAPI não retornou dados no momento.",
                    },
                }
            ],
            followups=[f"Listar notas do CNPJ {digits}", "Consultar portais SEFAZ"],
        )

    sit = str(data.get("situacao_cadastral") or "Desconhecida")
    sit_tone = "success" if "ATIVA" in sit.upper() else "danger"
    formatted_cnpj = f"{digits[:2]}.{digits[2:5]}.{digits[5:8]}/{digits[8:12]}-{digits[12:]}"

    rich_blocks = [
        {
            "type": "badges",
            "title": f"Cadastro CNPJ {formatted_cnpj}",
            "data": {
                "items": [
                    {"label": f"Situação: {sit}", "tone": sit_tone},
                    {"label": f"UF: {data.get('uf') or '-'}", "tone": "info"},
                ]
            },
        },
        {
            "type": "table",
            "title": "Dados Cadastrais (BrasilAPI)",
            "data": {
                "columns": [
                    {"key": "campo", "label": "Campo"},
                    {"key": "valor", "label": "Informação"},
                ],
                "rows": [
                    {"campo": "CNPJ", "valor": formatted_cnpj},
                    {"campo": "Razão Social", "valor": str(data.get("razao_social") or "-")},
                    {"campo": "Situação Cadastral", "valor": sit},
                    {"campo": "Município / UF", "valor": f"{data.get('municipio') or '-'} / {data.get('uf') or '-'}"},
                    {"campo": "CNAE Principal", "valor": str(data.get("cnae_fiscal") or "-")},
                ],
            },
        },
    ]

    uf = str(data.get("uf") or "")
    return ToolOutcome(
        ok=True,
        summary=f"{data.get('razao_social')} ({formatted_cnpj}) — Situação: {sit} ({uf}).",
        data={"valid": True, "found": True, **data},
        rich_blocks=rich_blocks,
        followups=[
            f"Listar notas do CNPJ {digits}",
            f"Qual a regra de ICMS em {uf}?" if uf else "Consultar tabelas CFOP",
        ],
    )


def _tool_lookup_cep_or_municipio(args: dict[str, Any], _ctx: ToolContext) -> ToolOutcome:
    cep = digits_only(str(args.get("cep") or ""))
    ibge = digits_only(str(args.get("codigo_ibge") or ""))

    if cep:
        if len(cep) != 8:
            return ToolOutcome(
                ok=False,
                summary="CEP inválido: deve conter exatamente 8 dígitos.",
                data={"valid": False, "cep": cep},
                rich_blocks=[{"type": "alert", "title": "CEP inválido", "data": {"level": "error", "message": "Informe um CEP com 8 dígitos numéricos."}}],
                followups=[],
            )
        res = lookup_cep_brasilapi(cep)
        if not res:
            return ToolOutcome(ok=False, summary=f"CEP {cep} não encontrado.", data={"cep": cep}, rich_blocks=[], followups=[])
        return ToolOutcome(
            ok=True,
            summary=f"CEP {cep}: {res.get('street')}, {res.get('neighborhood')}, {res.get('city')}/{res.get('state')}.",
            data=res,
            rich_blocks=[
                {
                    "type": "table",
                    "title": f"Consulta CEP {cep}",
                    "data": {
                        "columns": [{"key": "campo", "label": "Campo"}, {"key": "valor", "label": "Valor"}],
                        "rows": [
                            {"campo": "Logradouro", "valor": str(res.get("street") or "-")},
                            {"campo": "Bairro", "valor": str(res.get("neighborhood") or "-")},
                            {"campo": "Cidade / UF", "valor": f"{res.get('city') or '-'} / {res.get('state') or '-'}"},
                        ],
                    },
                }
            ],
            followups=[f"Ver legislação de {res.get('state')}" if res.get("state") else "Consultar CFOP"],
        )

    if ibge:
        if len(ibge) != 7:
            return ToolOutcome(
                ok=False,
                summary="Código IBGE inválido: deve conter exatamente 7 dígitos.",
                data={"valid": False, "codigo_ibge": ibge},
                rich_blocks=[{"type": "alert", "title": "Código IBGE inválido", "data": {"level": "error", "message": "Informe o código IBGE com 7 dígitos."}}],
                followups=[],
            )
        res = lookup_municipio_ibge(ibge)
        if not res:
            return ToolOutcome(ok=False, summary=f"Município IBGE {ibge} não encontrado.", data={"codigo_ibge": ibge}, rich_blocks=[], followups=[])
        return ToolOutcome(
            ok=True,
            summary=f"Município IBGE {ibge}: {res.get('nome')}/{res.get('uf')}.",
            data=res,
            rich_blocks=[],
            followups=[],
        )

    return ToolOutcome(ok=False, summary="Informe um CEP (8 dígitos) ou código IBGE (7 dígitos).", data={}, rich_blocks=[], followups=[])


def _expand_loaded_files(raw_files: list[tuple[str, bytes]]) -> list[tuple[str, bytes]]:
    expanded: list[tuple[str, bytes]] = []
    for fname, content in raw_files:
        if len(content) > MAX_FILE_BYTES:
            continue
        if fname.lower().endswith(".zip"):
            try:
                with zipfile.ZipFile(io.BytesIO(content)) as zf:
                    total_size = 0
                    for info in zf.infolist()[:100]:
                        if info.is_dir() or not info.filename.lower().endswith(".xml"):
                            continue
                        if info.file_size > MAX_FILE_BYTES or total_size + info.file_size > 25 * 1024 * 1024:
                            continue
                        expanded.append((info.filename, zf.read(info.filename)))
                        total_size += info.file_size
            except zipfile.BadZipFile:
                continue
        else:
            expanded.append((fname, content))
    return expanded


def _tool_auditar_xml_fiscal(args: dict[str, Any], ctx: ToolContext) -> ToolOutcome:
    loaded_files: list[tuple[str, bytes]] = []
    if ctx.attachment_ids:
        loaded_files = _expand_loaded_files(load_chat_attachments(ctx.user_id, ctx.attachment_ids))
    inline_xml = str(args.get("xml_content") or "").strip()
    if inline_xml:
        loaded_files.append(("xml_colado.xml", inline_xml.encode("utf-8")))
    sample_id = str(args.get("sample_id") or "").strip().lower()
    if not loaded_files and sample_id:
        sample = SAMPLES.get("todos" if sample_id == "todos" else ({"nfe": "nfe_valida", "nfse": "nfse_erros"}.get(sample_id, sample_id)))
        if sample_id == "todos":
            loaded_files = [(name, xml.encode("utf-8")) for name, xml in SAMPLES.values()]
        elif sample:
            loaded_files = [(sample[0], sample[1].encode("utf-8"))]

    if not loaded_files:
        response = ToolResponse(
            llm_context={"resumo": "Nenhum item auditado; anexe um XML fiscal para iniciar.", "apontamentos": []},
            ui_blocks=[{
                "type": "alert_banner",
                "severity": "warning",
                "title": "Anexe um XML fiscal",
                "description": "Envie um arquivo .xml ou .zip com XMLs fiscais para auditar IBS/CBS/IS.",
            }],
        ).model_dump(mode="json")
        return ToolOutcome(
            ok=False,
            summary="Nenhum arquivo XML ou ZIP foi anexado para auditoria.",
            data=response["llm_context"],
            rich_blocks=response["ui_blocks"],
            followups=["Auditar nota fiscal de exemplo"],
            llm_context=response["llm_context"],
            ui_blocks=response["ui_blocks"],
        )

    audit_findings: list[dict[str, Any]] = []
    historical_anomalies: list[dict[str, Any]] = []
    item_count = 0
    valid_xml_files: list[tuple[str, bytes]] = []
    xml_files: list[tuple[str, bytes]] = []
    for filename, content in loaded_files:
        if not filename.lower().endswith(".xml"):
            continue
        root_name, _root = parse_xml_root(content)
        if root_name is None or root_name in INVOICE_ROOTS:
            xml_files.append((filename, content))
    if not xml_files:
        response = ToolResponse(
            llm_context={"resumo": "Nenhum XML fiscal foi encontrado nos anexos.", "apontamentos": []},
            ui_blocks=[{
                "type": "alert_banner",
                "severity": "warning",
                "title": "Nenhum XML encontrado",
                "description": "Anexe um arquivo .xml ou um .zip que contenha XMLs fiscais.",
            }],
        ).model_dump(mode="json")
        return ToolOutcome(
            ok=False,
            summary="O anexo não contém arquivos XML para auditoria.",
            data=response["llm_context"],
            rich_blocks=response["ui_blocks"],
            followups=["Anexar XML fiscal"],
            llm_context=response["llm_context"],
            ui_blocks=response["ui_blocks"],
        )
    for filename, content in xml_files:
        response = audit_invoice_xml(content, empresa_id=ctx.empresa_id)
        context = response["llm_context"]
        audit_findings.extend(context["apontamentos"])
        historical_anomalies.extend(context.get("anomalias_historicas", []))
        if not any(row["tag"] == "XML" for row in context["apontamentos"]):
            valid_xml_files.append((filename, content))
        try:
            item_count += int(context["resumo"].split(" item(ns)")[0])
        except (ValueError, IndexError):
            pass

    response = build_audit_response(
        audit_findings,
        item_count,
        historical_anomalies=historical_anomalies,
    )

    parsed_map: dict[str, ParsedInvoice] = {}
    for fname, content in valid_xml_files:
        try:
            _root, invoice = parse_invoice_xml(content, filename=fname)
            parsed_map[fname] = invoice
        except Exception:
            pass
    if valid_xml_files:
        batch = review_batch(valid_xml_files)
        save_batch_report(ctx.user_id, batch, parsed_invoices=parsed_map)

    context = response["llm_context"]
    ui_blocks = response["ui_blocks"]
    all_findings = [
        *context["apontamentos"],
        *context.get("anomalias_historicas", []),
    ]

    return ToolOutcome(
        ok=not any(f["severidade"]["variant"] == "danger" for f in all_findings),
        summary=context["resumo"],
        data=context,
        rich_blocks=ui_blocks,
        followups=["Diagnosticar uma rejeição SEFAZ", "Gerar revisão completa dos XMLs"],
        llm_context=context,
        ui_blocks=ui_blocks,
    )


def _infer_document_model(text: str, explicit: str | None = None) -> str | None:
    cleaned = str(explicit or "").strip()
    if cleaned:
        return cleaned
    if re.search(r"\b(?:NFS-?E|DPS|E\d{4})\b", text, re.IGNORECASE):
        return "NFS-e/DPS"
    if re.search(r"\b(?:CT-?E\s*OS|MODELO\s*67|MDF?-?E)\b", text, re.IGNORECASE):
        if re.search(r"\b(?:CT-?E\s*OS|MODELO\s*67)\b", text, re.IGNORECASE):
            return "CT-e OS"
    if re.search(r"\b(?:NFC-?E|MODELO\s*65)\b", text, re.IGNORECASE):
        return "NFC-e"
    if re.search(r"\b(?:NF-?E|MODELO\s*55)\b", text, re.IGNORECASE):
        return "NF-e"
    return None


def _summarize_catalog_entry(entry: ErrorCatalogEntry) -> dict[str, Any]:
    rules = list(entry.rules or [])
    rule_ids: list[str] = []
    fields: list[str] = []
    locations: list[str] = []
    validities: list[str] = []
    official_sources: list[str] = []
    categories: list[str] = []
    corrections: list[str] = []
    applications: list[str] = []
    business_rules: list[str] = []

    def _add_unique(target: list[str], value: Any) -> None:
        text = str(value or "").strip()
        if text and text not in target:
            target.append(text)

    for rule in rules:
        _add_unique(rule_ids, rule.get("rule_id"))
        _add_unique(categories, rule.get("category"))
        _add_unique(business_rules, rule.get("business_rule"))
        _add_unique(fields, rule.get("fields_to_check"))
        _add_unique(locations, rule.get("system_location"))
        _add_unique(corrections, rule.get("correction"))
        _add_unique(applications, rule.get("application"))
        _add_unique(validities, rule.get("validity"))
        _add_unique(official_sources, rule.get("official_source"))

    crossref = entry.cavok_crossref or {}
    cavok_routes = list(crossref.get("routes") or [])
    cavok_menus = list(crossref.get("menus") or [])
    cavok_gaps = list(crossref.get("gap_notes") or [])
    cavok_field_items: list[str] = []
    cavok_paths: list[str] = []
    for mapping in (crossref.get("mappings") or [])[:3]:
        module = mapping.get("module", "")
        menu = mapping.get("menu", "")
        route = mapping.get("route", "")
        table = mapping.get("table", "")
        fields_preview = ", ".join(
            f"**{item['label']}**"
            for item in (mapping.get("fields") or [])[:4]
        )
        location_path = f"{module} > {menu}" if module and menu else (menu or "")
        if location_path:
            cavok_paths.append(f"{location_path} ({table})")
        if location_path and fields_preview:
            cavok_field_items.append(f"{location_path} ({table}): {fields_preview}")

    return {
        "codigo": entry.code,
        "modelo_documental": entry.document_model or "NF-e",
        "titulo": entry.title,
        "severidade": entry.severity,
        "categoria": "; ".join(categories) or None,
        "regra_ids": rule_ids[:8],
        "regras_negocio": business_rules[:4],
        "campos_xml_conferir": "; ".join(fields) or None,
        "onde_conferir_sistema": "; ".join(locations) or None,
        "cavok_rotas": "; ".join(cavok_routes) or None,
        "cavok_menus": "; ".join(cavok_menus) or None,
        "cavok_caminhos": " | ".join(cavok_paths) or None,
        "cavok_campos": " | ".join(cavok_field_items) or None,
        "cavok_cobertura": crossref.get("coverage"),
        "cavok_lacunas": " | ".join(cavok_gaps) or None,
        "aplicacao": "; ".join(applications) or None,
        "vigencia": "; ".join(validities) or None,
        "como_corrigir": "; ".join(corrections) or entry.how_to_fix,
        "fonte_oficial": "; ".join(official_sources) or entry.source,
        "fontes_catalogo": entry.source,
        "total_regras": len(rules),
    }


def _resolve_error_entries(
    lookup_key: str,
    context_text: str,
    explicit_model: str | None = None,
) -> tuple[ErrorCatalogEntry | None, list[ErrorCatalogEntry], str | None]:
    document_model = _infer_document_model(context_text, explicit_model)
    catalog_entry = lookup_error_code(lookup_key, document_model)
    if catalog_entry is not None:
        return catalog_entry, [catalog_entry], document_model
    candidates = lookup_error_candidates(lookup_key, document_model)
    if len(candidates) == 1:
        return candidates[0], candidates, document_model
    return None, candidates, document_model


def _tool_diagnosticar_rejeicao_sefaz(args: dict[str, Any], ctx: ToolContext) -> ToolOutcome:
    raw_code = str(args.get("codigo_cstat") or "").strip()
    message = str(args.get("mensagem_erro") or "").strip()
    explicit_model = str(args.get("document_model") or "").strip() or None
    code_match = re.search(r"\b(E\d{4}|\d{3,4})\b", f"{raw_code} {message}", re.IGNORECASE)
    code = (code_match.group(1).upper() if code_match else re.sub(r"\D", "", raw_code))

    fallback_diagnoses = {
        "539": ("Chave de acesso divergente", "Ajustar a chave da NF-e ao conteúdo da autorização/Notação da Nota Técnica.", "infNFe/@Id / chNFe / protNFe"),
        "225": ("Rejeição por duplicidade de NF-e", "Não retransmitir a mesma série/número com chave já autorizada; cancelar a operação válida ou emitir nova com novo número.", "NFe/infNFe/ide/cNF, nNF e série"),
        "656": ("Consumo indevido do documento", "Verificar repetição da mesma operação ou inconsistência no protocolo autorizado.", "protNFe / infProt / chNFe"),
        "302": ("Assinatura rejeitada", "Regerar a assinatura digital com o certificado correto, canalização URI e DigestValue válidos.", "Signature/SignedInfo/Reference / DigestValue"),
    }

    catalog_entry, candidates, inferred_model = _resolve_error_entries(
        code or message,
        f"{raw_code} {message}",
        explicit_model,
    )

    if catalog_entry is not None:
        info = _summarize_catalog_entry(catalog_entry)
        rows = [
            {"Campo": "Código / cStat", "Diagnóstico": f"{info['codigo']} ({info['modelo_documental']})"},
            {"Campo": "Motivo / Título", "Diagnóstico": info["titulo"]},
            {"Campo": "Mensagem original", "Diagnóstico": message or "-"},
            {"Campo": "Regra(s) de negócio", "Diagnóstico": " | ".join(info["regras_negocio"]) or catalog_entry.description},
            {"Campo": "Campos / Tags XML", "Diagnóstico": info["campos_xml_conferir"] or "-"},
            {"Campo": "Onde conferir no sistema", "Diagnóstico": info["onde_conferir_sistema"] or "-"},
            {"Campo": "Rotas / Campos CAVOK (TXT)", "Diagnóstico": info["cavok_campos"] or info["cavok_rotas"] or "-"},
            {"Campo": "Lacunas dicionário CAVOK", "Diagnóstico": info["cavok_lacunas"] or "-"},
            {"Campo": "Como corrigir", "Diagnóstico": info["como_corrigir"]},
            {"Campo": "Vigência / Aplicação", "Diagnóstico": info["vigencia"] or info["aplicacao"] or "-"},
            {"Campo": "Fonte oficial", "Diagnóstico": info["fonte_oficial"] or "-"},
        ]
        summary = f"Diagnóstico do código {info['codigo']} ({info['modelo_documental']}): {info['titulo']}."
        llm_ctx = {
            "trust": "server_authoritative",
            "diagnostico": info,
            "ambiguidade_modelos": False,
        }
        return ToolOutcome(
            ok=True,
            summary=summary,
            data={"codigo_cstat": info["codigo"], "mensagem_erro": message, "catalog_entry": catalog_entry.model_dump(), **info},
            rich_blocks=[
                {
                    "type": "table",
                    "title": f"Diagnóstico Oficial — Código {info['codigo']} ({info['modelo_documental']})",
                    "data": {
                        "columns": [{"key": "Campo", "label": "Campo"}, {"key": "Diagnóstico", "label": "Diagnóstico"}],
                        "rows": rows,
                    },
                }
            ],
            followups=["Auditar XML anexado", "Consultar Nota Técnica vigente", "Consultar outro código ou modelo"],
            llm_context=llm_ctx,
        )

    if len(candidates) > 1:
        summaries = [_summarize_catalog_entry(item) for item in candidates]
        models_label = ", ".join(s["modelo_documental"] for s in summaries)
        return ToolOutcome(
            ok=True,
            summary=f"O código {code} existe em mais de um modelo ({models_label}). Qual tipo de documento você está emitindo?",
            data={"codigo_cstat": code, "mensagem_erro": message, "candidate_entries": [c.model_dump() for c in candidates]},
            rich_blocks=[],
            followups=[f"Estou emitindo {s['modelo_documental']} (código {code})" for s in summaries[:3]],
            llm_context={
                "trust": "server_authoritative",
                "codigo": code,
                "ambiguidade_modelos": True,
                "modelos_possiveis": [s["modelo_documental"] for s in summaries],
                "instrucao": "Pergunte antes ao usuário qual tipo de documento ele está emitindo e não dê múltiplas versões.",
            },
        )

    cause, correction, tag = fallback_diagnoses.get(
        code,
        (
            "Rejeição não localizada no catálogo local",
            "Confirmar o modelo documental (NF-e 55, NFC-e 65, CT-e OS 67 ou NFS-e/DPS), a Nota Técnica vigente e os campos citados no retorno.",
            "Tag mencionada em 'mensagem_erro'",
        ),
    )
    return ToolOutcome(
        ok=code in fallback_diagnoses,
        summary=f"Diagnóstico da rejeição {code or 'informada'}: {cause}.",
        data={"codigo_cstat": code, "mensagem_erro": message, "cause": cause, "tag": tag, "inferred_model": inferred_model},
        rich_blocks=[
            {
                "type": "table",
                "title": "Diagnóstico da Rejeição SEFAZ",
                "data": {
                    "columns": [
                        {"key": "Campo", "label": "Campo"},
                        {"key": "Diagnóstico", "label": "Diagnóstico"},
                    ],
                    "rows": [
                        {"Campo": "cStat", "Diagnóstico": code or "-"},
                        {"Campo": "Mensagem original", "Diagnóstico": message or "-"},
                        {"Campo": "Causa raiz", "Diagnóstico": cause},
                        {"Campo": "Tag XML para ajustar", "Diagnóstico": tag},
                        {"Campo": "Correção", "Diagnóstico": correction},
                    ],
                },
            }
        ],
        followups=["Exibir Nota Técnica correspondente", "Auditar XML anexado"],
    )


def _tool_diagnosticar_retorno_sefaz(args: dict[str, Any], ctx: ToolContext) -> ToolOutcome:
    loaded_files: list[tuple[str, bytes]] = []
    if ctx.attachment_ids:
        loaded_files = _expand_loaded_files(load_chat_attachments(ctx.user_id, ctx.attachment_ids))
    inline_xml = str(args.get("xml_content") or "").strip()
    if inline_xml:
        loaded_files.append(("xml_colado.xml", inline_xml.encode("utf-8")))

    documents: list[tuple[str, bytes]] = []
    for filename, content in loaded_files:
        if not filename.lower().endswith(".xml"):
            continue
        root_name, _root = parse_xml_root(content)
        if root_name in RETURN_ROOTS:
            documents.append((filename, content))
    if not documents:
        block = {
            "type": "alert_banner",
            "severity": "warning",
            "title": "XML de retorno não encontrado",
            "description": (
                "Anexe ou cole um XML com raiz retEnviNFe, retConsReciNFe, retEvento, "
                "retInutNFe ou retDistDFeInt."
            ),
        }
        context = {"resumo": "Nenhum XML de retorno SEFAZ foi encontrado.", "cstats_retornados": []}
        return ToolOutcome(
            ok=False,
            summary=context["resumo"],
            data=context,
            rich_blocks=[block],
            followups=["Anexar XML de retorno da SEFAZ"],
            llm_context=context,
            ui_blocks=[block],
        )

    contexts: list[dict[str, Any]] = []
    blocks: list[dict[str, Any]] = []
    detail_titles: set[str] = set()
    for filename, content in documents:
        try:
            result = diagnose_return_xml(content)
        except ValueError as exc:
            block = {
                "type": "alert_banner",
                "severity": "warning",
                "title": f"Não foi possível analisar {filename}",
                "description": str(exc),
            }
            blocks.append(block)
            continue
        contexts.append(result["llm_context"])
        for result_block in result["ui_blocks"]:
            if result_block.get("type") == "detail_card":
                title = str(result_block.get("title") or "")
                if title in detail_titles:
                    continue
                detail_titles.add(title)
            blocks.append(result_block)

    all_results = [
        item
        for context in contexts
        for item in context.get("cstats_retornados", [])
    ]
    summary = (
        f"{len(documents)} XML(s) de retorno analisado(s), com {len(all_results)} ocorrência(s) de cStat."
        if contexts
        else "Nenhum XML de retorno válido pôde ser analisado."
    )
    context = {
        "resumo": summary,
        "chaves_analisadas": sorted(
            {key for item in contexts for key in item.get("chaves_analisadas", [])}
        ),
        "cstats_retornados": all_results,
        "instrucoes_correcao": [
            instruction
            for item in contexts
            for instruction in item.get("instrucoes_correcao", [])
        ],
    }
    return ToolOutcome(
        ok=not any(item["tipo_retorno"] in {"REJEICAO", "DENEGACAO"} for item in all_results),
        summary=summary,
        data=context,
        rich_blocks=blocks,
        followups=["Enviar o XML original da NF-e para auditoria e correção automática"],
        llm_context=context,
        ui_blocks=blocks,
    )


def _tool_review_xml_attachments(args: dict[str, Any], ctx: ToolContext) -> ToolOutcome:
    sample_id = str(args.get("sample_id") or "").strip().lower()
    loaded_files: list[tuple[str, bytes]] = []

    if ctx.attachment_ids:
        raw_files = load_chat_attachments(ctx.user_id, ctx.attachment_ids)
        loaded_files = _expand_loaded_files(raw_files)

    if not loaded_files and sample_id:
        if sample_id == "todos":
            loaded_files = [(name, xml.encode("utf-8")) for name, xml in SAMPLES.values()]
        else:
            aliases = {"nfe": "nfe_valida", "nfse": "nfse_erros"}
            resolved = aliases.get(sample_id, sample_id)
            sample = SAMPLES.get(resolved)
            if sample is not None:
                loaded_files = [(sample[0], sample[1].encode("utf-8"))]

    if not loaded_files:
        return ToolOutcome(
            ok=False,
            summary="Nenhum arquivo XML ou ZIP foi anexado nesta mensagem.",
            data={"error": "NO_ATTACHMENTS"},
            rich_blocks=[
                {
                    "type": "alert",
                    "title": "Envie um arquivo XML para revisar",
                    "data": {
                        "level": "info",
                        "message": "Arraste ou anexe um ou mais arquivos .xml/.zip na barra inferior para validar estrutura, regras fiscais e cálculos matemáticos.",
                    },
                }
            ],
            followups=["Revisar nota fiscal de exemplo (NF-e)", "Listar notas emitidas nos últimos 7 dias"],
        )

    parsed_map: dict[str, ParsedInvoice] = {}
    for fname, content in loaded_files:
        try:
            _root, inv = parse_invoice_xml(content, filename=fname)
            parsed_map[fname] = inv
        except Exception:
            pass

    batch = review_batch(loaded_files)
    save_batch_report(ctx.user_id, batch, parsed_invoices=parsed_map)

    doc_rows = []
    issue_items = []
    total_taxes_sum = Decimal("0")
    total_val_sum = Decimal("0")

    for doc in batch.reports:
        val_num = Decimal(str(doc.summary.total_value or "0").replace(",", ".")) if doc.summary.total_value else Decimal("0")
        total_val_sum += val_num
        inv = parsed_map.get(doc.filename)
        if inv is not None:
            iss_v = inv.nfse_service.valor_iss if inv.nfse_service and inv.nfse_service.valor_iss else Decimal("0")
            total_taxes_sum += (
                inv.totals.v_icms
                + inv.totals.v_ipi
                + inv.totals.v_pis
                + inv.totals.v_cofins
                + iss_v
            )
        status_label = _status_badge_label(doc.status)
        doc_rows.append(
            {
                "arquivo": doc.filename,
                "tipo": doc.document_type.upper(),
                "numero": doc.summary.number or "-",
                "emitente": doc.summary.emitter_name or doc.summary.emitter_document or "-",
                "valor": _format_currency(val_num),
                "status": status_label,
                "criticos": doc.counts.get("critico", 0),
                "alertas": doc.counts.get("alerta", 0),
            }
        )
        for iss in doc.issues[:12]:
            issue_items.append(
                {
                    "filename": doc.filename,
                    "code": iss.code,
                    "severity": iss.severity,
                    "category": iss.category,
                    "message": iss.message,
                    "location": iss.location,
                    "suggestion": iss.suggestion,
                }
            )

    rich_blocks: list[dict[str, Any]] = [
        {
            "type": "kpi_grid",
            "title": "Resultado da Revisão Fiscal",
            "data": {
                "cards": [
                    {"label": "Arquivos Analisados", "value": str(batch.total_files), "tone": "neutral"},
                    {"label": "Aprovadas", "value": str(batch.approved_count), "tone": "success"},
                    {"label": "Com Alertas", "value": str(batch.warning_count), "tone": "warning"},
                    {"label": "Rejeitadas", "value": str(batch.rejected_count), "tone": "danger"},
                    {"label": "Valor Total", "value": _format_currency(total_val_sum), "tone": "accent"},
                ]
            },
        },
        {
            "type": "table",
            "title": "Notas Revisadas",
            "data": {
                "columns": [
                    {"key": "arquivo", "label": "Arquivo"},
                    {"key": "tipo", "label": "Tipo"},
                    {"key": "numero", "label": "Número"},
                    {"key": "emitente", "label": "Emitente"},
                    {"key": "valor", "label": "Valor"},
                    {"key": "status", "label": "Status", "badge": True},
                    {"key": "criticos", "label": "Erros"},
                ],
                "rows": doc_rows,
            },
        },
    ]

    if issue_items:
        rich_blocks.append(
            {
                "type": "issue_list",
                "title": f"Inconsistências Detectadas ({batch.total_issues})",
                "data": {"items": issue_items},
            }
        )

    first_key = batch.reports[0].summary.access_key if batch.reports else None
    followups = ["Resumo de impostos do mês", "Simular Reforma Tributária (IBS/CBS) para este valor"]
    if first_key:
        followups.insert(0, f"Validar chave de acesso {first_key}")

    return ToolOutcome(
        ok=True,
        summary=(
            f"Revisão concluída: {batch.total_files} arquivo(s), "
            f"{batch.approved_count} aprovada(s), {batch.warning_count} com alertas, "
            f"{batch.rejected_count} rejeitada(s) ({batch.total_issues} apontamento(s))."
        ),
        data={
            "total_files": batch.total_files,
            "approved_count": batch.approved_count,
            "warning_count": batch.warning_count,
            "rejected_count": batch.rejected_count,
            "total_issues": batch.total_issues,
            "total_value": round(total_val_sum, 2),
            "total_taxes_estimated": round(total_taxes_sum, 2),
            "reports": [r.model_dump(mode="json") for r in batch.reports],
        },
        rich_blocks=rich_blocks,
        followups=followups[:3],
    )


def _tool_search_fiscal_tables(args: dict[str, Any], _ctx: ToolContext) -> ToolOutcome:
    table = str(args.get("table") or "cfop").strip().lower()
    query = str(args.get("query") or "").strip()
    filt = str(args.get("filter") or "ALL").strip()

    if table == "cfop":
        items = search_cfop(query=query, op_type=filt)[:15]
        columns = [
            {"key": "code", "label": "CFOP"},
            {"key": "type", "label": "Operação"},
            {"key": "description", "label": "Descrição"},
        ]
        title = "Tabela CFOP"
    elif table == "ncm":
        res = search_ncm(query=query, use_live_api=False)
        items = res.get("items", [])[:15]
        columns = [
            {"key": "code", "label": "NCM"},
            {"key": "description", "label": "Descrição"},
            {"key": "unit", "label": "Unidade"},
        ]
        title = "Tabela NCM Oficial"
    elif table == "reforma":
        items = search_reforma(query=query, cst=filt)[:15]
        columns = [
            {"key": "cIndOp", "label": "cIndOp"},
            {"key": "cClassTrib", "label": "cClassTrib"},
            {"key": "cst", "label": "CST"},
            {"key": "operacao", "label": "Operação"},
        ]
        title = "Tabela Reforma Tributária (IBS/CBS)"
    elif table == "nfse_services":
        items = search_nfse_services(query=query, group=filt)[:15]
        columns = [
            {"key": "code", "label": "LC 116"},
            {"key": "nbs", "label": "NBS"},
            {"key": "cIndOp", "label": "cIndOp"},
            {"key": "aliquota", "label": "Alíq."},
            {"key": "description", "label": "Descrição"},
        ]
        title = "Serviços NFS-e (LC 116 / NBS)"
    else:
        items = search_uf_portals(query=query)[:27]
        columns = [
            {"key": "uf", "label": "UF"},
            {"key": "name", "label": "Estado"},
            {"key": "sefaz_url", "label": "Portal SEFAZ"},
        ]
        title = "Portais SEFAZ / Contribuinte"

    rich_blocks = [
        {
            "type": "table",
            "title": f"{title} ({len(items)} resultado(s))",
            "data": {"columns": columns, "rows": items},
        }
    ] if items else []

    return ToolOutcome(
        ok=True,
        summary=f"{title}: encontrado(s) {len(items)} registro(s) para '{query or 'todos'}'.",
        data={"table": table, "count": len(items), "items": items},
        rich_blocks=rich_blocks,
        followups=[
            "Simular transição IBS/CBS para R$ 10.000,00",
            "Consultar tabelas NCM",
            "Ver Notas Técnicas da Reforma Tributária",
        ],
    )


def _tool_lookup_cavok_dictionary(args: dict[str, Any], _ctx: ToolContext) -> ToolOutcome:
    limit = args.get("limit", 30)
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
        return ToolOutcome(
            ok=False,
            summary="O limite da consulta ao dicionário deve ser um inteiro entre 1 e 100.",
            data={"error": "INVALID_LIMIT"},
            rich_blocks=[],
            followups=[],
        )
    reference = search_cavok_fields(
        route=str(args.get("route") or "") or None,
        module=str(args.get("module") or "") or None,
        field_name=str(args.get("field_name") or "") or None,
        query=str(args.get("query") or "") or None,
        limit=limit,
    )
    linked_refs = sorted(
        {
            ref
            for item in reference["matches"]
            for ref in item["fiscal_references"]
        }
    )
    linked_status = summarize_linked_fiscal_references(linked_refs)
    reference["linked_reference_status"] = linked_status

    rich_blocks: list[dict[str, Any]] = []
    if reference["matches"]:
        by_location: dict[tuple[str, str, str, str], list[str]] = {}
        table_rows: list[dict[str, str]] = []
        for item in reference["matches"]:
            key = (item["module"], item["menu"], item["table"])
            by_location.setdefault(key, []).append(f"{item['label']} (`{item['name']}`)")
            table_rows.append(
                {
                    "caminho": f"{item['module']} > {item['menu']}",
                    "tabela": item["table"],
                    "campo": f"{item['label']} (`{item['name']}`)",
                }
            )
        location_lines = [
            f"- **{mod} > {menu}** (`{table}`): " + ", ".join(fields)
            for (mod, menu, table), fields in by_location.items()
        ]
        summary = (
            f"**Onde ajustar no Cavok** ({reference['total_matches']} campo(s) encontrado(s) em `{reference['source_document']}`):\n"
            + "\n".join(location_lines)
        )
        rich_blocks.append(
            {
                "type": "table",
                "title": "Onde ajustar no Cavok (Dicionário de Dados)",
                "data": {
                    "columns": [
                        {"key": "caminho", "label": "Módulo > Menu"},
                        {"key": "tabela", "label": "Tabela"},
                        {"key": "campo", "label": "Campo (Rótulo / ID)"},
                    ],
                    "rows": table_rows[:30],
                },
            }
        )
    else:
        route_lines = [
            f"- **{item['module']} > {item['menu']}**"
            for item in reference["routes"]
        ]
        summary = (
            f"**Onde conferir no Cavok** (nenhum campo específico filtrado; {reference['route_count']} rotas disponíveis em `{reference['source_document']}`):\n"
            + "\n".join(route_lines)
        )
    if linked_status:
        status_text = "; ".join(
            f"{name}: {detail['status']}"
            for name, detail in linked_status.items()
        )
        summary += f"\n\nSituação das referências fiscais vinculadas: {status_text}."
    return ToolOutcome(
        ok=True,
        summary=summary,
        data=reference,
        rich_blocks=rich_blocks,
        followups=["Consultar referência fiscal vinculada", "Validar formatos de campos CAVOK"],
    )


def _tool_lookup_fiscal_reference(args: dict[str, Any], _ctx: ToolContext) -> ToolOutcome:
    dataset = str(args.get("dataset") or "").strip().lower()
    try:
        as_of = date.fromisoformat(str(args["as_of"])) if args.get("as_of") else date.today()
    except ValueError:
        return ToolOutcome(
            ok=False,
            summary="Data de referência inválida; use o formato YYYY-MM-DD.",
            data={"error": "INVALID_AS_OF"},
            rich_blocks=[],
            followups=[],
        )

    if dataset == "icms":
        origin = str(args.get("origin_uf") or "").strip().upper()
        destination = str(args.get("destination_uf") or "").strip().upper()
        if not origin or not destination:
            return ToolOutcome(
                ok=False,
                summary="Informe as UFs de origem e destino para consultar ICMS interestadual; para operação interna, use a mesma UF nos dois campos.",
                data={"error": "MISSING_UF"},
                rich_blocks=[],
                followups=[],
            )
        imported = args.get("imported_qualifying_goods", False)
        if not isinstance(imported, bool):
            return ToolOutcome(
                ok=False,
                summary="O indicador de mercadoria importada elegível precisa ser verdadeiro ou falso.",
                data={"error": "INVALID_IMPORT_CLASSIFICATION"},
                rich_blocks=[],
                followups=[],
            )
        rule = resolve_interstate_icms(
            origin,
            destination,
            imported_qualifying_goods=imported,
            as_of=as_of,
        )
        result: dict[str, Any] = {"dataset": dataset, "as_of": as_of.isoformat(), "interstate_rule": rule}
        summary = ""
        if rule["rate_pct"] is not None:
            summary = (
                f"ICMS interestadual aplicável: {rule['rate_pct']}% "
                f"({origin} → {destination}). Vigência desde {rule['effective_from']}; "
                f"base legal: {rule['source']}."
            )
        else:
            summary = (
                f"Alíquota de ICMS não informada para {origin} → {destination}. "
                f"Status: {rule['status']}. Data de referência: {as_of.isoformat()}; "
                f"base legal/referência: {rule.get('source') or 'não identificada'}."
            )
        if rule.get("warning"):
            summary += f" **Atenção:** {rule['warning']}"

        difal_requested = args.get("difal_requested", False)
        if not isinstance(difal_requested, bool):
            return ToolOutcome(
                ok=False,
                summary="O indicador de consulta ao DIFAL precisa ser verdadeiro ou falso.",
                data={"error": "INVALID_DIFAL_FLAG"},
                rich_blocks=[],
                followups=[],
            )
        if difal_requested:
            final_consumer = args.get("final_consumer")
            taxpayer = args.get("recipient_is_icms_taxpayer")
            if final_consumer is not None and not isinstance(final_consumer, bool):
                return ToolOutcome(
                    ok=False,
                    summary="Informe final_consumer como verdadeiro ou falso.",
                    data={"error": "INVALID_FINAL_CONSUMER"},
                    rich_blocks=[],
                    followups=[],
                )
            if taxpayer is not None and not isinstance(taxpayer, bool):
                return ToolOutcome(
                    ok=False,
                    summary="Informe recipient_is_icms_taxpayer como verdadeiro ou falso.",
                    data={"error": "INVALID_RECIPIENT_TAXPAYER"},
                    rich_blocks=[],
                    followups=[],
                )
            difal = resolve_difal(
                origin,
                destination,
                final_consumer=final_consumer,
                recipient_is_icms_taxpayer=taxpayer,
                imported_qualifying_goods=imported,
                as_of=as_of,
            )
            result["difal"] = difal
            summary += f"\n\n**DIFAL:** {difal['status']}. Base legal: {difal['source']}."
            if difal.get("warning"):
                summary += f" {difal['warning']}"
        result["status"] = rule["status"]
        return ToolOutcome(
            ok=True,
            summary=summary,
            data=result,
            rich_blocks=[],
            followups=["Consultar alíquota interna vigente no destino", "Validar enquadramento do produto e benefício fiscal"],
        )

    if dataset == "mva":
        ncm = digits_only(str(args.get("ncm") or ""))
        cest = digits_only(str(args.get("cest") or "")) if args.get("cest") else ""
        if len(ncm) != 8 or (cest and len(cest) != 7):
            return ToolOutcome(
                ok=False,
                summary="Informe NCM com 8 dígitos e, se aplicável, CEST com 7 dígitos.",
                data={"error": "INVALID_PRODUCT_CODE"},
                rich_blocks=[],
                followups=[],
            )
        reference = get_mva_reference(
            ncm=ncm,
            cest=cest or None,
            origin_uf=str(args.get("origin_uf") or "") or None,
            destination_uf=str(args.get("destination_uf") or "") or None,
            as_of=as_of,
        )
        result = {"dataset": dataset, "as_of": as_of.isoformat(), **reference}
        if reference["records"]:
            record = reference["records"][0]
            summary = (
                f"MVA localizada para NCM {record['ncm']} ({record['origin_uf']} → {record['destination_uf']}): "
                f"original {record['mva_original_pct']}%, ajustada {record['mva_adjusted_pct']}%. "
                f"Vigência {record['effective_from']} a {record.get('effective_to') or 'indeterminada'}; "
                f"base legal informada: {record['source']}. Status: {reference['status']}."
            )
        else:
            summary = (
                f"Não há MVA carregada para NCM {ncm} na data {as_of.isoformat()}. "
                "Status: pendente_legislacao_local. Não estime MVA nem ICMS-ST; é necessária a norma "
                "estadual, convênio/protocolo aplicável e validação por UF de origem/destino."
            )
        return ToolOutcome(ok=True, summary=summary, data=result, rich_blocks=[], followups=["Consultar a legislação estadual de ICMS-ST"])

    if dataset == "iss":
        municipality = digits_only(str(args.get("municipality_code") or ""))
        service = str(args.get("service_code") or "").strip()
        if len(municipality) != 7 or not re.fullmatch(r"\d{1,2}\.\d{2}", service):
            return ToolOutcome(
                ok=False,
                summary="Informe o código IBGE municipal com 7 dígitos e o item LC 116 (ex.: 01.01).",
                data={"error": "INVALID_ISS_QUERY"},
                rich_blocks=[],
                followups=[],
            )
        reference = get_iss_reference(
            municipality_code=municipality,
            service_code=service,
            as_of=as_of,
        )
        result = {"dataset": dataset, "as_of": as_of.isoformat(), **reference}
        if reference["records"]:
            record = reference["records"][0]
            summary = (
                f"ISS municipal localizado: {record['rate_pct']}% para o serviço {service}, município "
                f"{municipality}. Vigência {record['effective_from']} a {record.get('effective_to') or 'indeterminada'}; "
                f"retenção {record['withholding']}; base legal informada: {record['source']}. "
                f"Status: {record['status']}."
            )
        else:
            summary = (
                f"Alíquota específica de ISS não carregada para o município {municipality}, serviço {service}. "
                "Status: pendente_legislacao_local. A LC 116/2003, art. 8º-A, estabelece a faixa federal "
                "de 2% a 5%; retenção depende das hipóteses legais (art. 6º) e da legislação municipal. "
                "Não foi assumida alíquota nem retenção."
            )
        return ToolOutcome(ok=True, summary=summary, data=result, rich_blocks=[], followups=["Consultar lei municipal vigente e regra de retenção"])

    return ToolOutcome(
        ok=False,
        summary="Dataset inválido. Use icms, mva ou iss.",
        data={"error": "INVALID_DATASET"},
        rich_blocks=[],
        followups=[],
    )


def _tool_simulate_tax_reform(args: dict[str, Any], ctx: ToolContext) -> ToolOutcome:
    base_value = args.get("base_value")
    if base_value is None:
        summary_data = get_tax_period_summary(ctx.user_id, days=30)
        base_value = summary_data["total_value"] or 10000.0
    base_val = max(Decimal("0"), Decimal(str(base_value).replace(",", ".")))
    hundred = Decimal("100")
    cents = Decimal("0.01")

    schedule = [
        {"ano": "2026", "cbs_pct": "0,90%", "ibs_pct": "0,10%", "cbs": 0.9, "ibs": 0.1, "regra": "Teste compensável com PIS/COFINS"},
        {"ano": "2027", "cbs_pct": "8,80%", "ibs_pct": "0,10%", "cbs": 8.8, "ibs": 0.1, "regra": "CBS plena + extinção PIS/COFINS"},
        {"ano": "2028", "cbs_pct": "8,80%", "ibs_pct": "0,10%", "cbs": 8.8, "ibs": 0.1, "regra": "CBS plena e preparação para a transição do IBS"},
        {"ano": "2029", "cbs_pct": "8,80%", "ibs_pct": "1,77%", "cbs": 8.8, "ibs": 1.77, "regra": "10% de transição do IBS"},
        {"ano": "2030", "cbs_pct": "8,80%", "ibs_pct": "3,54%", "cbs": 8.8, "ibs": 3.54, "regra": "20% de transição do IBS"},
        {"ano": "2031", "cbs_pct": "8,80%", "ibs_pct": "5,31%", "cbs": 8.8, "ibs": 5.31, "regra": "30% de transição do IBS"},
        {"ano": "2032", "cbs_pct": "8,80%", "ibs_pct": "7,08%", "cbs": 8.8, "ibs": 7.08, "regra": "40% de transição do IBS"},
        {"ano": "2033", "cbs_pct": "8,80%", "ibs_pct": "17,70%", "cbs": 8.8, "ibs": 17.7, "regra": "Transição concluída (extinção ICMS/ISS)"},
    ]
    rows = []
    for row in schedule:
        cbs_v = (base_val * Decimal(str(row["cbs"])) / hundred).quantize(cents, rounding=ROUND_HALF_UP)
        ibs_v = (base_val * Decimal(str(row["ibs"])) / hundred).quantize(cents, rounding=ROUND_HALF_UP)
        tot_v = cbs_v + ibs_v
        liq_v = base_val - tot_v
        rows.append(
            {
                "ano": row["ano"],
                "cbs": _format_currency(cbs_v),
                "ibs": _format_currency(ibs_v),
                "split_payment": _format_currency(tot_v),
                "liquido": _format_currency(liq_v),
                "regra": row["regra"],
            }
        )

    rich_blocks = [
        {
            "type": "kpi_grid",
            "title": "Simulador Reforma Tributária (EC 132 / LC 214)",
            "data": {
                "cards": [
                    {"label": "Base de Cálculo", "value": _format_currency(base_val), "tone": "accent"},
                    {"label": "Teste 2026 (1,0%)", "value": _format_currency(base_val * 0.01), "tone": "info"},
                    {"label": "Pleno 2033 (26,5%)", "value": _format_currency(base_val * 0.265), "tone": "warning"},
                ]
            },
        },
        {
            "type": "table",
            "title": "Projeção de Transição & Split Payment (2026–2033)",
            "data": {
                "columns": [
                    {"key": "ano", "label": "Ano"},
                    {"key": "cbs", "label": "CBS"},
                    {"key": "ibs", "label": "IBS"},
                    {"key": "split_payment", "label": "Retido Split Payment"},
                    {"key": "liquido", "label": "Líquido Recebido"},
                    {"key": "regra", "label": "Fase"},
                ],
                "rows": rows,
            },
        },
    ]

    return ToolOutcome(
        ok=True,
        summary=f"Simulação IBS/CBS calculada sobre base de {_format_currency(base_val)}.",
        data={"base_value": base_val, "projections": rows},
        rich_blocks=rich_blocks,
        followups=[
            "Consultar tabela cClassTrib e cIndOp",
            "Ver Notas Técnicas IBS/CBS",
            "Resumo de impostos do mês",
        ],
    )


def _tool_lookup_error_or_faq(args: dict[str, Any], _ctx: ToolContext) -> ToolOutcome:
    query = str(args.get("query") or "").strip()
    code_match = re.search(r"\b(E\d{4}|\d{3,4})\b", query, re.IGNORECASE)
    lookup_key = code_match.group(1) if code_match else query
    explicit_model = str(args.get("document_model") or "").strip() or None
    catalog_entry, candidates, inferred_model = _resolve_error_entries(lookup_key, query, explicit_model)

    faq_res = answer_fiscal_question(query)
    faqs = list_faqs(query=query)[:5]

    rows = [
        {
            "codigo": f.get("code") or "-",
            "categoria": f.get("category") or "-",
            "titulo": f.get("question") or "-",
            "solucao": f.get("answer") or "-",
        }
        for f in faqs
    ]

    rich_blocks: list[dict[str, Any]] = []
    structured_candidates = [_summarize_catalog_entry(item) for item in candidates]

    if catalog_entry:
        info = structured_candidates[0]
        model_label = f" — {catalog_entry.document_model}" if catalog_entry.document_model else ""
        badge_items = [{"label": f"Severidade: {catalog_entry.severity.upper()}", "tone": "danger"}]
        if info["modelo_documental"]:
            badge_items.append({"label": f"Modelo: {info['modelo_documental']}", "tone": "info"})
        if info["total_regras"]:
            badge_items.append({"label": f"Regras mapeadas: {info['total_regras']}", "tone": "neutral"})
        rich_blocks.append(
            {
                "type": "badges",
                "title": f"Código {catalog_entry.code}{model_label} — {catalog_entry.title}",
                "data": {"items": badge_items},
            }
        )
        detail_rows = [
            {"campo": "Regra / Causa", "detalhe": " | ".join(info["regras_negocio"]) or catalog_entry.description},
            {"campo": "Campos / Tags XML", "detalhe": info["campos_xml_conferir"] or "-"},
            {"campo": "Onde conferir no sistema", "detalhe": info["onde_conferir_sistema"] or "-"},
            {"campo": "Rotas / Campos CAVOK (TXT)", "detalhe": info["cavok_campos"] or info["cavok_rotas"] or "-"},
            {"campo": "Lacunas dicionário CAVOK", "detalhe": info["cavok_lacunas"] or "-"},
            {"campo": "Como corrigir", "detalhe": info["como_corrigir"]},
            {"campo": "Vigência / Aplicação", "detalhe": info["vigencia"] or info["aplicacao"] or "-"},
            {"campo": "Fonte oficial", "detalhe": info["fonte_oficial"] or "-"},
        ]
        rich_blocks.append(
            {
                "type": "table",
                "title": f"Detalhamento Técnico — {catalog_entry.code} ({info['modelo_documental']})",
                "data": {
                    "columns": [
                        {"key": "campo", "label": "Item"},
                        {"key": "detalhe", "label": "Detalhamento"},
                    ],
                    "rows": detail_rows,
                },
            }
        )
    elif len(structured_candidates) > 1:
        rich_blocks.append(
            {
                "type": "table",
                "title": f"Código {lookup_key} encontrado em múltiplos modelos documentais",
                "data": {
                    "columns": [
                        {"key": "modelo", "label": "Modelo"},
                        {"key": "titulo", "label": "Ocorrência"},
                        {"key": "campos", "label": "Campos / Tags XML"},
                        {"key": "correcao", "label": "Como corrigir"},
                    ],
                    "rows": [
                        {
                            "modelo": item["modelo_documental"],
                            "titulo": item["titulo"],
                            "campos": item["campos_xml_conferir"] or "-",
                            "correcao": item["como_corrigir"],
                        }
                        for item in structured_candidates
                    ],
                },
            }
        )

    if rows:
        rich_blocks.append(
            {
                "type": "table",
                "title": "Referências na Base de Conhecimento SEFAZ",
                "data": {
                    "columns": [
                        {"key": "codigo", "label": "Código"},
                        {"key": "categoria", "label": "Categoria"},
                        {"key": "titulo", "label": "Ocorrência"},
                        {"key": "solucao", "label": "Orientação"},
                    ],
                    "rows": rows,
                },
            }
        )

    if catalog_entry:
        info = structured_candidates[0]
        summary = f"Código {catalog_entry.code} ({info['modelo_documental']}): {catalog_entry.title}."
        llm_ctx: dict[str, Any] = {
            "trust": "server_authoritative",
            "ambiguidade_modelos": False,
            "erro": info,
            "faqs_relacionados": rows[:3],
        }
        followups = [
            f"Ver regras ou Notas Técnicas de {info['modelo_documental']}",
            "Listar notas rejeitadas",
            "Consultar tabela CFOP",
        ]
    elif len(structured_candidates) > 1:
        models_label = ", ".join(item["modelo_documental"] for item in structured_candidates)
        summary = f"O código {lookup_key} se aplica a mais de um documento ({models_label}). Qual tipo de documento você está emitindo?"
        llm_ctx = {
            "trust": "server_authoritative",
            "ambiguidade_modelos": True,
            "codigo": lookup_key,
            "modelos_possiveis": [item["modelo_documental"] for item in structured_candidates],
            "instrucao": "Pergunte antes ao usuário qual tipo de documento ele está emitindo e dê apenas uma versão após a confirmação.",
        }
        followups = [f"Estou emitindo {item['modelo_documental']} (código {lookup_key})" for item in structured_candidates[:3]]
    else:
        summary = faq_res.get("answer", "")
        llm_ctx = {
            "trust": "server_authoritative",
            "ambiguidade_modelos": False,
            "modelo_inferido": inferred_model,
            "faq_answer": faq_res,
            "faqs_relacionados": rows[:3],
        }
        followups = [
            "Listar notas rejeitadas",
            "Consultar Notas Técnicas da SEFAZ",
            "Consultar tabela CFOP",
        ]

    return ToolOutcome(
        ok=True,
        summary=summary,
        data={
            "catalog_entry": catalog_entry.model_dump() if catalog_entry else None,
            "candidate_entries": [c.model_dump() for c in candidates] if len(candidates) > 1 else [],
            "catalog_summary": structured_candidates[0] if catalog_entry else None,
            "faq_answer": faq_res,
        },
        rich_blocks=rich_blocks,
        followups=followups,
        llm_context=llm_ctx,
    )


def _tool_get_legislation_and_technical_notes(args: dict[str, Any], _ctx: ToolContext) -> ToolOutcome:
    uf = str(args.get("uf") or "").strip().upper()
    category = str(args.get("category") or "ALL").strip().upper()
    query = str(args.get("query") or "").strip()
    sync_live = bool(args.get("sync_live", False))

    if sync_live:
        run_sefaz_scraper(include_live=True)

    uf_rule = get_uf_tax_rule(uf) if uf else None
    notes = list_technical_notes(category=category, query=query)[:8]
    gazettes = search_gazettes(uf=uf, query=query)[:5] if (uf or query) else []

    rich_blocks: list[dict[str, Any]] = []
    if uf_rule:
        rich_blocks.append(
            {
                "type": "table",
                "title": f"Regra Tributária Estadual — {uf_rule.state_name} ({uf_rule.uf})",
                "data": {
                    "columns": [{"key": "campo", "label": "Regra"}, {"key": "detalhe", "label": "Vigência"}],
                    "rows": [
                        {"campo": "Alíquota Interna ICMS", "detalhe": uf_rule.icms_internal_rate},
                        {"campo": "Interestadual", "detalhe": uf_rule.icms_interstate},
                        {"campo": "DIFAL", "detalhe": uf_rule.difal_note},
                        {"campo": "Portal Oficial", "detalhe": uf_rule.official_portal},
                    ],
                },
            }
        )

    if notes:
        rich_blocks.append(
            {
                "type": "table",
                "title": "Notas Técnicas SEFAZ & Reforma Tributária",
                "data": {
                    "columns": [
                        {"key": "code", "label": "Código"},
                        {"key": "category", "label": "Categoria"},
                        {"key": "published_at", "label": "Data"},
                        {"key": "title", "label": "Título"},
                    ],
                    "rows": [
                        {
                            "code": n.get("code") or "-",
                            "category": n.get("category") or "-",
                            "published_at": n.get("published_at") or "-",
                            "title": n.get("title") or "-",
                        }
                        for n in notes
                    ],
                },
            }
        )

    if not uf_rule and not notes and not uf:
        all_ufs = list_uf_tax_rules()[:10]
        rich_blocks.append(
            {
                "type": "table",
                "title": "Alíquotas Internas de ICMS por UF (amostra)",
                "data": {
                    "columns": [
                        {"key": "uf", "label": "UF"},
                        {"key": "state_name", "label": "Estado"},
                        {"key": "icms_internal_rate", "label": "ICMS Interno"},
                    ],
                    "rows": [r.model_dump() for r in all_ufs],
                },
            }
        )

    return ToolOutcome(
        ok=True,
        summary=(
            f"Regra {uf_rule.uf}: ICMS interno {uf_rule.icms_internal_rate}."
            if uf_rule
            else f"{len(notes)} Nota(s) Técnica(s) localizada(s)."
        ),
        data={
            "uf_rule": uf_rule.model_dump() if uf_rule else None,
            "technical_notes": notes,
            "tax_reform_notes": [n.model_dump() for n in TAX_REFORM_NOTES],
            "gazettes": [g.model_dump() for g in gazettes],
        },
        rich_blocks=rich_blocks,
        followups=[
            "Simular Reforma Tributária (IBS/CBS)",
            "Consultar tabela CFOP",
            "Resumo de impostos do mês",
        ],
    )


def _tool_consultar_impactos_legislativos(args: dict[str, Any], ctx: ToolContext) -> ToolOutcome:
    impact_id = args.get("marcar_lido_id")
    if impact_id is not None:
        if isinstance(impact_id, bool) or not isinstance(impact_id, int) or impact_id < 1:
            return ToolOutcome(
                ok=False,
                summary="O identificador do impacto a marcar como lido é inválido.",
                data={"error": "INVALID_IMPACT_ID"},
                rich_blocks=[],
                followups=[],
            )
        updated = mark_legislative_impact_read(ctx.user_id, impact_id)
        if not updated:
            return ToolOutcome(
                ok=False,
                summary="Impacto não encontrado para as empresas deste usuário.",
                data={"error": "IMPACT_NOT_FOUND"},
                rich_blocks=[],
                followups=[],
            )
        return ToolOutcome(
            ok=True,
            summary=f"Impacto legislativo {impact_id} marcado como lido.",
            data={"impacto_id": impact_id, "lido": True},
            rich_blocks=[
                {
                    "type": "alert_banner",
                    "severity": "info",
                    "title": "Impacto marcado como lido",
                    "description": "O alerta foi removido da lista de pendências.",
                }
            ],
            followups=["Consultar outros impactos legislativos"],
        )

    only_unread = args.get("apenas_nao_lidos", True)
    if not isinstance(only_unread, bool):
        return ToolOutcome(
            ok=False,
            summary="apenas_nao_lidos deve ser booleano.",
            data={"error": "INVALID_UNREAD_FILTER"},
            rich_blocks=[],
            followups=[],
        )
    impacts = get_legislative_impacts(ctx.user_id, unread_only=only_unread, limit=100)
    exposed_ncms = {
        ncm
        for impact in impacts
        for ncm in impact["motivos_match"].get("ncms_afetados", [])
    }
    exposed_value = sum(
        float(impact["motivos_match"].get("volume_financeiro_90d") or 0)
        for impact in impacts
    )
    columns = [
        {"key": "norma", "label": "Norma"},
        {"key": "ncms", "label": "NCMs Afetados", "format": "monospace"},
        {"key": "volume", "label": "Volume 90d"},
        {"key": "risco", "label": "Risco", "format": "badge"},
        {"key": "acao", "label": "Ação Recomendada"},
    ]
    rows = []
    for impact in impacts:
        matching = impact["motivos_match"]
        risk = impact["nivel_risco"]
        risk_variant = {"ALTO": "danger", "MEDIO": "warning", "BAIXO": "success"}.get(
            risk, "neutral"
        )
        rows.append(
            {
                "norma": (
                    f"{impact['norma_titulo']} "
                    f"({impact['tipo']} {impact['numero']}/{impact['ano']})"
                ),
                "ncms": ", ".join(matching.get("ncms_afetados", [])) or "Impacto estrutural",
                "volume": _format_currency(matching.get("volume_financeiro_90d")),
                "risco": {"label": risk, "variant": risk_variant},
                "acao": impact["acao_recomendada"],
                "row_actions": (
                    [
                        {
                            "label": "Marcar como lido",
                            "icon": "check-circle",
                            "action_type": "send_query",
                            "payload": (
                                f"Marcar impacto legislativo {impact['id']} como lido"
                            ),
                        }
                    ]
                    if not impact["lido"]
                    else []
                ),
            }
        )
    blocks = [
        {
            "type": "kpi_row",
            "title": "Exposição tributária identificada",
            "data": {
                "cards": [
                    {"label": "NCMs expostos", "value": str(len(exposed_ncms)), "tone": "warning"},
                    {"label": "Volume financeiro 90d", "value": _format_currency(exposed_value), "tone": "accent"},
                    {"label": "Impactos listados", "value": str(len(impacts)), "tone": "neutral"},
                ]
            },
        }
    ]
    if rows:
        blocks.append(
            {
                "type": "table",
                "title": "Impactos legislativos da sua operação",
                "data": {"columns": columns, "rows": rows},
            }
        )
    else:
        blocks.append(
            {
                "type": "alert_banner",
                "severity": "info",
                "title": "Nenhum impacto legislativo pendente",
                "description": (
                    "Não há impactos não lidos para as empresas do seu perfil."
                    if only_unread
                    else "Não há impactos legislativos registrados para as empresas do seu perfil."
                ),
            }
        )
    return ToolOutcome(
        ok=True,
        summary=f"{len(impacts)} impacto(s) legislativo(s) encontrado(s).",
        data={"impactos": impacts, "total_ncms": len(exposed_ncms), "volume_90d": exposed_value},
        rich_blocks=blocks,
        followups=["Consultar legislação vigente relacionada aos impactos"],
    )


def _tool_consultar_legislacao_ativa(args: dict[str, Any], _ctx: ToolContext) -> ToolOutcome:
    requested_uf = str(args["uf"]).upper() if args.get("uf") else None
    profile_ufs: list[str] = []
    if not requested_uf:
        with get_conn() as conn:
            has_companies = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='companies'"
            ).fetchone()
            if has_companies:
                profile_ufs = [
                    str(row["uf"]).upper()
                    for row in conn.execute(
                        "SELECT DISTINCT uf FROM companies WHERE user_id = ? AND trim(uf) != ''",
                        (_ctx.user_id,),
                    ).fetchall()
                ]
    result = consultar_legislacao_ativa(
        consulta=str(args.get("consulta") or ""),
        esfera=str(args["esfera"]) if args.get("esfera") else None,
        uf=requested_uf,
        data_referencia=str(args["data_referencia"]) if args.get("data_referencia") else None,
        ufs=profile_ufs,
    )
    llm_context = result["llm_context"]
    return ToolOutcome(
        ok=True,
        summary=str(llm_context["resumo"]),
        data=llm_context,
        rich_blocks=result["ui_blocks"],
        followups=[
            "Consultar outro dispositivo legal",
            "Verificar vigência de uma regra tributária",
        ],
        llm_context=llm_context,
        ui_blocks=result["ui_blocks"],
    )


def _tool_suggest_fiscal_codes(args: dict[str, Any], _ctx: ToolContext) -> ToolOutcome:
    desc = str(args.get("description") or "").strip()
    ncms = search_ncm(query=desc, use_live_api=False).get("items", [])[:5]
    cfops = search_cfop(query=desc)[:5]
    nfse = search_nfse_services(query=desc)[:5]
    reforma = search_reforma(query=desc)[:5]

    rows = []
    for n in ncms:
        rows.append({"tipo": "NCM", "codigo": n["code"], "descricao": n["description"]})
    for c in cfops:
        rows.append({"tipo": "CFOP", "codigo": c["code"], "descricao": c["description"]})
    for s in nfse:
        rows.append({"tipo": "LC 116 (NFS-e)", "codigo": s["code"], "descricao": s["description"]})
    for r in reforma:
        rows.append({"tipo": "cClassTrib", "codigo": r["cClassTrib"], "descricao": r["operacao"]})

    rich_blocks = (
        [
            {
                "type": "table",
                "title": f"Sugestões Fiscais para '{desc}'",
                "data": {
                    "columns": [
                        {"key": "tipo", "label": "Tabela"},
                        {"key": "codigo", "label": "Código"},
                        {"key": "descricao", "label": "Descrição"},
                    ],
                    "rows": rows,
                },
            }
        ]
        if rows
        else []
    )

    return ToolOutcome(
        ok=True,
        summary=f"Encontradas {len(rows)} sugestão(ões) de classificação fiscal para '{desc}'.",
        data={"description": desc, "ncm": ncms, "cfop": cfops, "nfse_services": nfse, "reforma": reforma},
        rich_blocks=rich_blocks,
        followups=["Consultar tabela NCM", "Consultar tabela CFOP"],
    )


def _tool_get_company_and_certificate_status(_args: dict[str, Any], ctx: ToolContext) -> ToolOutcome:
    cert = get_a1_certificate_metadata(ctx.user_id)
    with get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS companies (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                cnpj TEXT NOT NULL,
                razao_social TEXT NOT NULL,
                uf TEXT NOT NULL DEFAULT 'SP',
                regime_tributario TEXT NOT NULL DEFAULT 'Simples Nacional',
                created_at REAL NOT NULL,
                UNIQUE(user_id, cnpj)
            )
            """
        )
        rows = conn.execute(
            "SELECT cnpj, razao_social, uf, regime_tributario FROM companies WHERE user_id = ? ORDER BY razao_social ASC",
            (ctx.user_id,),
        ).fetchall()
    companies = [dict(r) for r in rows]

    badges = [
        {
            "label": f"Certificado A1: {'Ativo (' + cert.get('subject_cn', '') + ')' if cert.get('configured') else 'Não configurado'}",
            "tone": "success" if cert.get("configured") else "warning",
        },
        {"label": f"Empresas cadastradas: {len(companies)}", "tone": "info"},
    ]
    rich_blocks: list[dict[str, Any]] = [
        {"type": "badges", "title": "Ambiente Fiscal da Conta", "data": {"items": badges}},
    ]
    if companies:
        rich_blocks.append(
            {
                "type": "table",
                "title": "Empresas Vinculadas",
                "data": {
                    "columns": [
                        {"key": "cnpj", "label": "CNPJ"},
                        {"key": "razao_social", "label": "Razão Social"},
                        {"key": "uf", "label": "UF"},
                        {"key": "regime_tributario", "label": "Regime"},
                    ],
                    "rows": companies,
                },
            }
        )

    return ToolOutcome(
        ok=True,
        summary=f"{len(companies)} empresa(s) cadastrada(s); Certificado A1 {'configurado' if cert.get('configured') else 'não configurado'}.",
        data={"companies": companies, "certificate_a1": cert},
        rich_blocks=rich_blocks,
        followups=["Listar notas emitidas nos últimos 7 dias", "Resumo de impostos do mês"],
    )


def _tool_crossref_fiscal_matrix(args: dict[str, Any], ctx: ToolContext) -> ToolOutcome:
    query = str(args.get("query") or "").strip()
    include_web = bool(args.get("include_web", True))
    limit = int(args.get("limit") or 5)
    matrix = build_crossref_matrix(query, include_web=include_web, limit=max(1, min(limit, 8)))
    return ToolOutcome(
        ok=True,
        summary=(
            f"Cruzamento 4D para '{matrix['query']}': "
            f"{matrix['totais']['dicionario_dados']} campos ERP, "
            f"{matrix['totais']['regras_negocio']} regras de negócio, "
            f"{matrix['totais']['regras_sefaz']} regras SEFAZ, "
            f"{matrix['totais']['moc_e_web']} fontes MOC/Web."
        ),
        data=matrix,
        rich_blocks=[],
        followups=[],
    )


def _tool_search_web_fiscal(args: dict[str, Any], ctx: ToolContext) -> ToolOutcome:
    query = str(args.get("query") or "").strip()
    fiscal_context = bool(args.get("fiscal_context", True))
    if not query:
        return ToolOutcome(
            ok=False,
            summary="Informe o tema ou pergunta para pesquisar na web.",
            data={"items": []},
            rich_blocks=[],
            followups=[],
        )

    learned_matches = search_learned_documents(ctx.user_id, query=query, limit=2)
    web_results = search_web_sources(query, fiscal_context=fiscal_context, limit=6)
    local_faq = answer_fiscal_question(query)

    rows = [
        {
            "origem": r["official"],
            "provedor": r.get("provider") or "Web",
            "titulo": r["title"],
            "resumo": r["snippet"][:180] + ("..." if len(r["snippet"]) > 180 else "") if r["snippet"] else "-",
            "link": r["url"],
        }
        for r in web_results
    ]

    rich_blocks: list[dict[str, Any]] = []
    if rows:
        rich_blocks.append(
            {
                "type": "table",
                "title": f"Fontes Encontradas na Web ({len(rows)})",
                "data": {
                    "columns": [
                        {"key": "origem", "label": "Fonte", "badge": True},
                        {"key": "provedor", "label": "Motor"},
                        {"key": "titulo", "label": "Título"},
                        {"key": "resumo", "label": "Trecho"},
                        {"key": "link", "label": "Link"},
                    ],
                    "rows": rows,
                },
            }
        )
    else:
        rich_blocks.append(
            {
                "type": "alert",
                "title": "Sem resultados diretos em portais tributários",
                "data": {
                    "level": "info",
                    "message": "Os portais tributários externos não retornaram resultados relevantes; utilizei as bases fiscais locais.",
                },
            }
        )

    summary_lines: list[str] = []
    if learned_matches:
        summary_lines.append("**Nos seus documentos ensinados:**")
        for doc in learned_matches:
            summary_lines.append(f"- **{doc['filename']}** ({doc['file_type']}): {doc['summary'][:240]}")
    if web_results:
        summary_lines.append(f"Encontrei **{len(web_results)} referência(s) em portais tributários** para *{query}*:")
        for r in web_results[:4]:
            tag = f"[{r['official']} • {r.get('provider', 'Portal Tributário')}] "
            snippet_txt = f" — {r['snippet']}" if r["snippet"] else ""
            summary_lines.append(f"- {tag}[{r['title']}]({r['url']}){snippet_txt}")
    elif local_faq.get("answer") and not learned_matches:
        summary_lines.append(str(local_faq["answer"]))
    elif not learned_matches:
        summary_lines.append(f"Não encontrei referências em portais tributários nem correspondência exata para '{query}'.")

    followups = [
        "Ver Notas Técnicas recentes da SEFAZ",
        "Simular Reforma Tributária (IBS/CBS)",
    ]
    if web_results:
        followups.insert(0, f"Ler página {web_results[0]['url']}")

    return ToolOutcome(
        ok=True,
        summary="\n".join(summary_lines),
        data={"query": query, "web_results": web_results, "local_answer": local_faq.get("answer")},
        rich_blocks=rich_blocks,
        followups=followups[:3],
    )


def _tool_read_web_page(args: dict[str, Any], _ctx: ToolContext) -> ToolOutcome:
    url = str(args.get("url") or "").strip()
    page = fetch_web_page_summary(url)
    if page is None:
        return ToolOutcome(
            ok=False,
            summary=f"Não foi possível ler a URL `{url}` (verifique se é um endereço público HTTP/HTTPS válido).",
            data={"url": url, "ok": False},
            rich_blocks=[
                {
                    "type": "alert",
                    "title": "Leitura de URL indisponível",
                    "data": {"level": "warning", "message": "A URL é inválida, privada/interna ou bloqueou a leitura automática."},
                }
            ],
            followups=["Pesquisar legislação fiscal na web"],
        )

    rich_blocks = [
        {
            "type": "badges",
            "title": page["title"],
            "data": {"items": [{"label": page["official"], "tone": "info" if page["official"] == "Oficial" else "neutral"}]},
        }
    ]
    return ToolOutcome(
        ok=True,
        summary=f"**[{page['title']}]({page['url']})**\n\n{page['excerpt']}",
        data=page,
        rich_blocks=rich_blocks,
        followups=["Ver Notas Técnicas recentes da SEFAZ", "Resumo de impostos do mês"],
    )


def _tool_get_economic_rates(_args: dict[str, Any], _ctx: ToolContext) -> ToolOutcome:
    rates = fetch_brasilapi_rates()
    if not rates:
        return ToolOutcome(
            ok=False,
            summary="Não foi possível consultar as taxas oficiais (Selic/CDI/IPCA) na BrasilAPI no momento.",
            data={"items": []},
            rich_blocks=[],
            followups=[],
        )

    cards = [
        {"label": str(r.get("nome") or "-"), "value": f"{r.get('valor')}% a.a.", "tone": "info"}
        for r in rates[:4]
    ]
    rows = [
        {"indicador": str(r.get("nome") or "-"), "valor": f"{r.get('valor')}%"}
        for r in rates
    ]
    return ToolOutcome(
        ok=True,
        summary="Taxas oficiais consultadas em tempo real na BrasilAPI: "
        + ", ".join(f"**{r.get('nome')}** ({r.get('valor')}%)" for r in rates[:4])
        + ".",
        data={"rates": rates},
        rich_blocks=[
            {"type": "kpi_grid", "title": "Taxas Oficiais Vigentes (BrasilAPI)", "data": {"cards": cards}},
            {
                "type": "table",
                "title": "Indicadores Econômicos",
                "data": {
                    "columns": [
                        {"key": "indicador", "label": "Indicador"},
                        {"key": "valor", "label": "Taxa Atual"},
                    ],
                    "rows": rows,
                },
            },
        ],
        followups=["Simular Reforma Tributária (IBS/CBS)", "Resumo de impostos do mês"],
    )


def _tool_learn_from_attachments(args: dict[str, Any], ctx: ToolContext) -> ToolOutcome:
    if not ctx.attachment_ids:
        return ToolOutcome(
            ok=False,
            summary="Nenhum anexo foi enviado nesta mensagem.",
            data={"learned": []},
            rich_blocks=[],
            followups=[],
        )

    note = str(args.get("note") or "").strip()
    attachments = load_chat_attachments_full(ctx.user_id, ctx.attachment_ids)
    learned_rows: list[dict[str, Any]] = []
    extra_blocks: list[dict[str, Any]] = []

    for att in attachments:
        info = extract_attachment_info(att["filename"], att["content_type"], att["content_bytes"])
        text = info["text"] or (f"Imagem enviada ({info['mime_type']}): {note}" if info["is_image"] else "")
        if note and text and note not in text:
            content_to_store = f"[Contexto do usuário: {note}]\n\n{text}"
        else:
            content_to_store = text or note or f"Arquivo {att['filename']} ({att['size_bytes']} bytes)"

        summary_preview = " ".join(content_to_store.split())[:220]
        doc_id = save_learned_document(
            user_id=ctx.user_id,
            filename=att["filename"],
            file_type=info["file_type"],
            content_text=content_to_store,
            summary=summary_preview,
        )
        learned_rows.append(
            {
                "id": doc_id,
                "arquivo": att["filename"],
                "formato": info["file_type"].upper(),
                "caracteres": len(content_to_store),
                "status": "Aprendido",
                "resumo": summary_preview[:120] + ("..." if len(summary_preview) > 120 else ""),
            }
        )

        erp_batch = info.get("erp_batch")
        if erp_batch is not None:
            save_batch_report(ctx.user_id, erp_batch)
            extra_blocks.append(
                {
                    "type": "badges",
                    "title": f"JSON ERP Assimilado — {att['filename']}",
                    "data": {
                        "items": [
                            {"label": f"Aprovadas: {erp_batch.approved_count}", "tone": "success"},
                            {"label": f"Alertas: {erp_batch.warning_count}", "tone": "warning"},
                            {"label": f"Rejeitadas: {erp_batch.rejected_count}", "tone": "danger"},
                        ]
                    },
                }
            )

    rich_blocks: list[dict[str, Any]] = [
        {
            "type": "table",
            "title": f"Conteúdo Assimilado na Memória do Agente ({len(learned_rows)})",
            "data": {
                "columns": [
                    {"key": "arquivo", "label": "Arquivo"},
                    {"key": "formato", "label": "Formato"},
                    {"key": "status", "label": "Status", "badge": True},
                    {"key": "resumo", "label": "Trecho Extraído"},
                ],
                "rows": learned_rows,
            },
        },
        *extra_blocks,
    ]

    summary_lines = [
        f"Aprendi e salvei **{len(learned_rows)} anexo(s)** na sua base de conhecimento privada:"
    ]
    for row in learned_rows:
        summary_lines.append(f"- **{row['arquivo']}** (`{row['formato']}`): {row['resumo']}")
    summary_lines.append("\nVocê já pode fazer perguntas sobre esse conteúdo nas próximas mensagens.")

    return ToolOutcome(
        ok=True,
        summary="\n".join(summary_lines),
        data={"learned_count": len(learned_rows), "items": learned_rows},
        rich_blocks=rich_blocks,
        followups=[
            "O que você aprendeu dos meus documentos?",
            "Resumir pontos principais do documento enviado",
        ],
    )


def _tool_search_learned_knowledge(args: dict[str, Any], ctx: ToolContext) -> ToolOutcome:
    query = str(args.get("query") or "").strip()
    docs = search_learned_documents(ctx.user_id, query=query, limit=6)
    if not docs:
        return ToolOutcome(
            ok=True,
            summary="Ainda não há documentos salvos correspondentes a essa consulta. Envie um anexo (PDF, DOCX, XLSX, TXT, JSON, XML ou imagem) para eu aprender.",
            data={"items": []},
            rich_blocks=[],
            followups=["Listar notas emitidas nos últimos 7 dias"],
        )

    rows = [
        {
            "arquivo": d["filename"],
            "formato": str(d["file_type"]).upper(),
            "resumo": d["summary"][:180] + ("..." if len(d["summary"]) > 180 else ""),
        }
        for d in docs
    ]
    lines = [f"Encontrei **{len(docs)} registro(s)** nos documentos que você me ensinou:"]
    for d in docs[:3]:
        excerpt = " ".join(d["content_text"].split())[:350]
        lines.append(f"- **{d['filename']}** (`{d['file_type']}`): {excerpt}")

    return ToolOutcome(
        ok=True,
        summary="\n".join(lines),
        data={"items": docs},
        rich_blocks=[
            {
                "type": "table",
                "title": "Base Aprendida pelos Seus Anexos",
                "data": {
                    "columns": [
                        {"key": "arquivo", "label": "Arquivo"},
                        {"key": "formato", "label": "Formato"},
                        {"key": "resumo", "label": "Conteúdo Indexado"},
                    ],
                    "rows": rows,
                },
            }
        ],
        followups=["Pesquisar legislação complementar na web", "Resumo de impostos do mês"],
    )


def _tool_read_fiscal_json(args: dict[str, Any], ctx: ToolContext) -> ToolOutcome:
    raw_text = str(args.get("json_text") or "").strip()
    parsed = extract_inline_json(raw_text)
    if parsed is None:
        return ToolOutcome(
            ok=False,
            summary="Não foi possível identificar um JSON válido na mensagem.",
            data={},
            rich_blocks=[],
            followups=[],
        )
    analysis = analyze_fiscal_json(parsed, filename="json_chat.json")
    if ctx.user_id:
        save_learned_document(
            user_id=ctx.user_id,
            filename=f"json_{analysis['model'].lower().replace('/', '_').replace(' ', '_')}.json",
            file_type="json",
            content_text=analysis["knowledge_text"],
            summary=analysis["summary"],
        )
    return ToolOutcome(
        ok=True,
        summary=analysis["summary"],
        data={"model": analysis["model"], "doc_url": analysis["doc_url"]},
        rich_blocks=analysis["rich_blocks"],
        followups=[
            "Validar campos deste JSON com a documentação Focus NFe",
            "Consultar regras da Reforma Tributária (IBS/CBS)",
        ],
        llm_context={
            "trust": "server_authoritative",
            "modelo": analysis["model"],
            "resumo": analysis["summary"],
            "doc_url": analysis["doc_url"],
        },
    )


TOOL_HANDLERS: dict[str, Callable[[dict[str, Any], ToolContext], ToolOutcome]] = {
    "list_invoices": _tool_list_invoices,
    "get_tax_summary": _tool_get_tax_summary,
    "check_nfe_access_key": _tool_check_nfe_access_key,
    "lookup_cnpj": _tool_lookup_cnpj,
    "lookup_cep_or_municipio": _tool_lookup_cep_or_municipio,
    "review_xml_attachments": _tool_review_xml_attachments,
    "search_fiscal_tables": _tool_search_fiscal_tables,
    "lookup_fiscal_reference": _tool_lookup_fiscal_reference,
    "lookup_cavok_dictionary": _tool_lookup_cavok_dictionary,
    "simulate_tax_reform": _tool_simulate_tax_reform,
    "lookup_error_or_faq": _tool_lookup_error_or_faq,
    "get_legislation_and_technical_notes": _tool_get_legislation_and_technical_notes,
    "consultar_legislacao_ativa": _tool_consultar_legislacao_ativa,
    "consultar_impactos_legislativos": _tool_consultar_impactos_legislativos,
    "suggest_fiscal_codes": _tool_suggest_fiscal_codes,
    "get_company_and_certificate_status": _tool_get_company_and_certificate_status,
    "crossref_fiscal_matrix": _tool_crossref_fiscal_matrix,
    "search_web_fiscal": _tool_search_web_fiscal,
    "read_web_page": _tool_read_web_page,
    "get_economic_rates": _tool_get_economic_rates,
    "learn_from_attachments": _tool_learn_from_attachments,
    "read_fiscal_json": _tool_read_fiscal_json,
    "search_learned_knowledge": _tool_search_learned_knowledge,
    "auditar_xml_fiscal": _tool_auditar_xml_fiscal,
    "diagnosticar_rejeicao_sefaz": _tool_diagnosticar_rejeicao_sefaz,
    "diagnosticar_retorno_sefaz": _tool_diagnosticar_retorno_sefaz,
    "gerar_pacote_contabil": _tool_gerar_pacote_contabil,
    "preparar_manifestacao_destinatario": _tool_preparar_manifestacao_destinatario,
    "manifestar_nfe": _tool_manifestar_nfe,
}


def execute_tool(name: str, args: dict[str, Any], ctx: ToolContext) -> ToolOutcome:
    """Despacha a execução determinística de uma tool validada."""
    params = args or {}

    def finish(outcome: ToolOutcome, status: str) -> ToolOutcome:
        ctx.tool_executions.append(
            {"nome": name, "parametros": params, "status": status}
        )
        return outcome

    handler = TOOL_HANDLERS.get(name)
    if handler is None:
        return finish(ToolOutcome(
            ok=False,
            summary=f"Ferramenta desconhecida: {name}",
            data={"error": "UNKNOWN_TOOL"},
            rich_blocks=[],
            followups=[],
        ), "unknown")

    if not profile_allows_tool(ctx.access_profile, name):
        required = required_profile_for_tool(name) or "ADMIN"
        message = (
            f"Esta ação exige o perfil {required}; seu perfil atual é "
            f"{ctx.access_profile}."
        )
        return finish(ToolOutcome(
            ok=False,
            summary=message,
            data={"error": "PERMISSION_DENIED", "required_profile": required},
            rich_blocks=[{
                "type": "alert_banner",
                "severity": "warning",
                "title": "Ação não permitida",
                "description": message,
            }],
            followups=[],
        ), "denied")

    if name in EXTERNAL_CONTENT_TOOLS and ctx.private_data_seen:
        return finish(ToolOutcome(
            ok=False,
            summary="Acesso bloqueado: não é permitido consultar conteúdo externo após acessar dados privados do usuário.",
            data={"error": "UNTRUSTED_TOOL_CHAIN"},
            rich_blocks=[],
            followups=[],
        ), "blocked")

    if name in PRIVATE_DATA_TOOLS and ctx.external_content_seen:
        return finish(ToolOutcome(
            ok=False,
            summary="Acesso bloqueado: o modelo não pode acessar dados privados depois de processar conteúdo externo não confiável.",
            data={"error": "UNTRUSTED_TOOL_CHAIN"},
            rich_blocks=[],
            followups=[],
        ), "blocked")

    try:
        outcome = handler(params, ctx)
    except Exception:
        ctx.tool_executions.append(
            {"nome": name, "parametros": params, "status": "error"}
        )
        raise
    if outcome.ok and name in EXTERNAL_CONTENT_TOOLS:
        ctx.external_content_seen = True
    if outcome.ok and name in PRIVATE_DATA_TOOLS:
        ctx.private_data_seen = True
    return finish(outcome, "success" if outcome.ok else "failed")
