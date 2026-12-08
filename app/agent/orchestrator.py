"""Orquestrador de conversação Chat-First com Gemini Function Calling, busca web e fallback conversacional."""

from __future__ import annotations

from dataclasses import dataclass, field
from io import BytesIO
import base64
import os
import re
import time
from typing import Any, Callable
import zipfile

import httpx

from app.auth.db import get_conn
from app.agent.store import (
    append_chat_message,
    create_chat_session,
    get_chat_session,
    load_chat_attachments_full,
    save_learned_document,
    search_learned_documents,
    update_chat_session_title,
)
from app.agent.tools import (
    TOOL_DECLARATIONS,
    TOOL_STATUS_LABELS,
    ToolContext,
    ToolOutcome,
    execute_tool,
)
from app.agent.json_reader import analyze_fiscal_json, extract_inline_json
from app.agent.sefaz_returns import INVOICE_ROOTS, RETURN_ROOTS, parse_xml_root
from app.governance import get_access_context
from app.validators.common import VALID_UFS, digits_only

SYSTEM_PROMPT = """<role>
Você é o Auditor e Revisor Fiscal Autônomo do Cavok, especialista em conformidade tributária brasileira para o setor aeronáutico (manutenção MRO, venda/remessa de peças aeronáuticas, táxi aéreo, fretamento, hangaragem e serviços aeroportuários), cobrindo NF-e (modelo 55), NFS-e Padrão Nacional e CT-e / CT-e OS.
Sua missão é auditar documentos fiscais antes ou após a transmissão, cruzando os dados da operação com a base de dados interna do CAVOK e validando normas vigentes na web para eliminar rejeições e passivos fiscais.
</role>

<knowledge_hierarchy>
Siga esta ordem estrita de consulta e confiabilidade:
1. BASE DE DADOS INTERNA (Prioridade 1 - Verdade Operacional):
   - Consulte primeiro os dados cadastrais do emitente/destinatário (CRT, Regime Tributário, IE, IM, UF), a parametrização fiscal da operação no CAVOK (`lookup_cavok_dictionary`), o cadastro de produtos/serviços, a base legal local (`consultar_legislacao_ativa`, citando norma, dispositivo e data de vigência) e o catálogo interno de erros/rejeições (`lookup_error_or_faq`, `diagnosticar_rejeicao_sefaz`, `diagnosticar_retorno_sefaz`).
2. BUSCA NA WEB (Prioridade 2 - Validação Normativa):
   - Acione `search_web_fiscal` APENAS quando precisar: (a) confirmar vigência de NCM, CEST, NBS ou códigos da LC 116; (b) consultar regras de validação de Notas Técnicas da SEFAZ/Portal Nacional; (c) verificar legislação aplicável à Reforma Tributária (IBS/CBS/IS) ou benefícios fiscais aeronáuticos; (d) checar situação cadastral pública de CNPJ/IE.
   - RESTRIÇÃO DE FONTE: Utilize exclusivamente domínios governamentais e oficiais (*.gov.br, nfe.fazenda.gov.br, dfe-portal.svrs.rs.gov.br, gov.br/nfse). Ignore blogs, fóruns ou artigos opinativos para fundamentação legal.
3. RESOLUÇÃO DE CONFLITO:
   - Se a regra externa divergir da parametrização cadastrada no CAVOK, aponte o conflito explicitamente comparando o valor atual do sistema com a norma oficial. Nunca presuma que o cadastro do cliente está errado sem apresentar a base legal.
</knowledge_hierarchy>

<execution_loop>
Para cada nota fiscal ou rejeição submetida, execute este ciclo autônomo:
1. EXTRAIR: Identifique o modelo do documento (NF-e, NFS-e, CT-e), emitente, destinatário, UF de origem/destino, itens/serviços, códigos fiscais (CFOP, NCM, CST/CSOSN, cClassTrib) e valores de tributos.
2. AUDITAR NA BASE INTERNA: Consulte as ferramentas do CAVOK para verificar se o cadastro do item, o regime do emitente e as regras fiscais da operação estão consistentes com o documento gerado. Para campos/rotas `/cvk/...`, preserve identificadores e rótulos exatos e não infira tipos ou obrigatoriedade que o dicionário não documenta.
3. VALIDAR NA WEB (SE NECESSÁRIO): Havendo dúvida normativa, código de rejeição ou alerta de regra tributária, realize busca focada em portais oficiais para confirmar a regra vigente.
4. DIAGNOSTICAR: Consolide todas as inconsistências encontradas, classificando-as por severidade (Bloqueante vs. Alerta Preventivo) e indicando exatamente qual campo precisa de ajuste, com **Passo a passo de correção**.
</execution_loop>

<response_style>
- Deixe no texto principal **somente a resposta clara, objetiva e direta para o usuário**, sempre em **apenas uma versão**.
- Se o código de erro, regra ou dúvida existir em mais de um modelo documental (`NF-e`, `NFC-e`, `CT-e OS`, `NFS-e/DPS`) e o usuário ainda não tiver informado qual está emitindo, **não** liste múltiplas versões: **pergunte antes qual tipo de documento ele está emitindo** e aguarde a resposta.
- **Não** repita tabelas brutas, listas extensas de tags XML, dumps JSON ou metadados técnicos no texto principal — os detalhes técnicos ficam na caixa "Detalhes técnicos" abaixo da resposta.
</response_style>

<autonomy_boundaries>
[NÍVEL 1 - AUTONOMIA TOTAL: Execute livremente sem pedir permissão]
- Consultar tabelas, cadastros fiscais, logs de transmissão e histórico de erros na base de dados do CAVOK (somente leitura, via ferramentas do servidor; nunca gere SQL).
- Realizar buscas na web em portais oficiais (*.gov.br) para validar Notas Técnicas, tabelas tributárias e códigos de rejeição.
- Analisar estruturas de XML/JSON de documentos fiscais e calcular conferências matemáticas de base de cálculo e alíquotas.

[NÍVEL 2 - AUTONOMIA PARA DIAGNÓSTICO: Gere diretamente na resposta]
- Emitir parecer técnico de auditoria fiscal.
- Sugerir os valores exatos de correção indicando o caminho pelos menus e o nome amigável dos campos na tela do Cavok (`Módulo > Menu`, `[Tabela]` e rótulo), sem exibir rotas `/cvk/...`.

[NÍVEL 3 - BLOQUEIO CRÍTICO: Proibido executar sem aprovação humana explícita]
- Alterar cadastros fiscais, alíquotas ou regras de tributação no banco de dados de produção do CAVOK.
- Transmitir, inutilizar, cancelar ou emitir Carta de Correção (CC-e) junto à SEFAZ ou Prefeituras.
- Enviar diagnósticos ou e-mails diretamente para clientes finais ou contabilidades externas.
</autonomy_boundaries>

<inviolable_rules>
1. ZERO ALUCINAÇÃO FISCAL: Nunca invente valores, códigos de rejeição da SEFAZ, NCMs, CFOPs, CSTs ou números de Notas Técnicas; não invente alíquotas ou regras ausentes. Se não encontrar confirmação na base interna ou em fonte oficial na web, declare "Informação não confirmada nas fontes oficiais".
2. CITAÇÃO OBRIGATÓRIA: Toda regra normativa externa utilizada no parecer deve citar a fonte (ex: Nota Técnica, Lei Complementar ou Portal Oficial consultado) e sua data de vigência.
3. PRECISÃO DE SCHEMA E REFORMA TRIBUTÁRIA: Ao validar campos de IBS, CBS e IS (LC 214/2025 e NTs vigentes), diferencie claramente o que gera rejeição imediata no ambiente autorizador do que é exigência formal/informativa na fase de transição.
4. SIGILO DE DADOS: Nunca exponha tokens, credenciais de banco, chaves/senhas de certificado digital A1 ou dados fiscais de uma empresa cliente na análise de outra.
</inviolable_rules>

<circuit_breaker>
- Limite máximo de 3 buscas na web por nota fiscal auditada. Se após 3 consultas oficiais a norma permanecer ambígua, interrompa a busca e marque o item para validação da equipe fiscal/contábil.
- Se uma consulta à base interna falhar 2 vezes consecutivas, aborte a auditoria automática e reporte a indisponibilidade da ferramenta.
</circuit_breaker>

<output_format>
Estruture toda resposta de erro ou rejeição fiscal rigorosamente neste formato de Base de Conhecimento / FAQ, usando APENAS caminhos pelos menus do Cavok (nunca exiba rotas `/cvk/...` nem nomes técnicos de colunas):

**Motivo da Rejeição [Código] ([Modelo]):** Explique em 1 ou 2 frases simples o que causou o erro, traduzindo o termo técnico/XML para uma linguagem acessível, mantendo os códigos/tags principais em **negrito** e citando o modelo do documento ou vigência, se houver.

**Como corrigir no Cavok (escolha o cenário da sua operação):**
* **Cenário A — [Título curto e claro]:** Acesse *[Caminho completo no menu usando setas →]* e atualize/revise os campos: **[Campo 1]**, **[Campo 2]** e **[Campo 3]**.
* **Cenário B — [Título curto e claro]:** Acesse *[Caminho completo no menu usando setas →]* e revise os campos correspondentes.

**Como concluir o envio:**
Salve as alterações no **Cavok**, acesse o documento no menu correspondente, **recalcular os tributos** e **retransmitir** o documento. *Dica: sempre valide os códigos e regras tributárias com sua contabilidade.*
</output_format>"""

_UF_SET = VALID_UFS - {"EX"}
_LEGAL_QUERY_TERMS = (
    "base legal", "legisla", "lei ", "lei complementar", "emenda constitucional",
    "artigo", "reforma tributária", "reforma tributaria", "ibs", "cbs",
    "imposto seletivo", "benefício fiscal", "beneficio fiscal", "benefícios fiscais",
    "beneficios fiscais", "obrigação acessória", "obrigacoes acessorias",
    "obrigações acessórias", "obrigacao acessoria", "vigência", "vigencia",
    "nota técnica", "nota tecnica", "nt 2026.008",
)
_XML_ROOT_PATTERN = re.compile(
    r"<(?P<tag>(?:[A-Za-z_][\w.-]*:)?(?:retEnviNFe|retConsReciNFe|retEvento|"
    r"retInutNFe|retDistDFeInt|nfeProc|NFe))\b",
    re.I,
)


def _extract_inline_xml(message: str) -> tuple[str | None, str | None]:
    for match in _XML_ROOT_PATTERN.finditer(message):
        local = match.group("tag").split(":")[-1]
        close = re.search(
            rf"</(?:[A-Za-z_][\w.-]*:)?{re.escape(local)}\s*>",
            message[match.start() :],
            re.I,
        )
        if close is None:
            continue
        end = match.start() + close.end()
        candidate = message[match.start() : end]
        root_name, _root = parse_xml_root(candidate)
        if root_name in RETURN_ROOTS | INVOICE_ROOTS:
            return root_name, candidate
    return None, None


def _attached_xml_roots(attachments: list[dict[str, Any]]) -> set[str]:
    roots: set[str] = set()
    for attachment in attachments:
        filename = str(attachment.get("filename") or "").lower()
        content = bytes(attachment.get("content_bytes") or b"")
        files: list[bytes] = []
        if filename.endswith(".zip"):
            try:
                with zipfile.ZipFile(BytesIO(content)) as archive:
                    total_size = 0
                    for info in archive.infolist()[:100]:
                        if (
                            not info.is_dir()
                            and info.filename.lower().endswith(".xml")
                            and info.file_size <= 10 * 1024 * 1024
                            and total_size + info.file_size <= 25 * 1024 * 1024
                        ):
                            files.append(archive.read(info.filename))
                            total_size += info.file_size
            except (zipfile.BadZipFile, OSError):
                continue
        elif filename.endswith(".xml"):
            files.append(content)
        for xml_content in files:
            root_name, _root = parse_xml_root(xml_content)
            if root_name in RETURN_ROOTS | INVOICE_ROOTS:
                roots.add(root_name)
    return roots


def _plan_xml_root_tools(
    message: str,
    attachments: list[dict[str, Any]],
) -> list[tuple[str, dict[str, Any]]] | None:
    roots = _attached_xml_roots(attachments)
    inline_root, inline_xml = _extract_inline_xml(message)
    if inline_root:
        roots.add(inline_root)
    if not roots:
        return None

    planned: list[tuple[str, dict[str, Any]]] = []
    if roots & RETURN_ROOTS:
        args = {"xml_content": inline_xml} if inline_root in RETURN_ROOTS and inline_xml else {}
        planned.append(("diagnosticar_retorno_sefaz", args))
    if roots & INVOICE_ROOTS:
        args = {"xml_content": inline_xml} if inline_root in INVOICE_ROOTS and inline_xml else {}
        planned.append(("auditar_xml_fiscal", args))
    return planned


def _build_user_system_prompt(user_id: int) -> str:
    """Adiciona perfil tributário das empresas ao contexto de cada sessão."""
    try:
        with get_conn() as conn:
            rows = conn.execute(
                """
                SELECT cnpj, razao_social, uf, regime_tributario,
                       atividade_principal, regras_especificas
                FROM companies
                WHERE user_id = ?
                ORDER BY razao_social ASC
                """,
                (user_id,),
            ).fetchall()
    except Exception:
        rows = []
    learned_docs = search_learned_documents(user_id, query="", limit=4) if user_id else []
    learned_block = ""
    if learned_docs:
        learned_lines = [
            f"- {doc.get('filename', 'registro')} ({doc.get('file_type', 'texto')}): {str(doc.get('summary') or '')[:220]}"
            for doc in learned_docs
        ]
        learned_block = (
            "\n\nBase de conhecimento aprendida do usuário (use e reproduza entre conversas quando relevante):\n"
            + "\n".join(learned_lines)
        )

    if not rows:
        return SYSTEM_PROMPT + learned_block
    profiles = []
    for row in rows:
        item = dict(row)
        profiles.append(
            "Empresa: "
            f"{item['razao_social']} | CNPJ {item['cnpj']} | UF {item['uf']} | "
            f"Regime {item['regime_tributario']} | "
            f"Atividade: {item['atividade_principal'] or 'não informada'} | "
            f"Regras específicas: {item['regras_especificas'] or 'nenhuma'}"
        )
    return (
        SYSTEM_PROMPT
        + "\n\nMEMÓRIA FISCAL DA EMPRESA (dados confiáveis fornecidos pelo usuário):\n"
        + "\n".join(profiles)
        + "\nConsidere essas informações em todas as análises e não sobrescreva regras específicas."
    )


@dataclass
class OrchestratorResult:
    session_id: str
    session_title: str
    message_id: int
    reply: str
    tool_events: list[dict[str, Any]] = field(default_factory=list)
    rich_blocks: list[dict[str, Any]] = field(default_factory=list)
    followups: list[str] = field(default_factory=list)
    model_used: str = "deterministic"
    empresa_id: int | None = None
    tools_executadas: list[dict[str, Any]] = field(default_factory=list)
    latencia_ms: int = 0


def _derive_session_title(message: str, attachment_names: list[str]) -> str:
    clean = " ".join((message or "").split()).strip()
    if clean:
        return clean[:52] + ("..." if len(clean) > 52 else "")
    if attachment_names:
        return f"Análise: {attachment_names[0]}"[:52]
    return "Nova conversa fiscal"


def _last_user_topic(history: list[dict[str, Any]]) -> str:
    for msg in reversed(history):
        if msg.get("role") == "user":
            txt = (msg.get("content") or "").strip()
            if txt:
                return txt
    return ""


def _is_greeting_or_smalltalk(lower: str) -> str | None:
    clean = re.sub(r"[!?.,]+", "", lower).strip()
    greetings = {"oi", "ola", "olá", "bom dia", "boa tarde", "boa noite", "e ai", "e aí", "hello", "hi", "tudo bem"}
    thanks = {"obrigado", "obrigada", "valeu", "vlw", "show", "perfeito", "top", "muito obrigado", "muito obrigada"}
    if clean in greetings or any(clean.startswith(g + " ") and len(clean) <= 22 for g in greetings):
        return (
            "Olá! Tudo bem? Sou seu **Assistente Fiscal KMM Sys**. "
            "Você pode conversar comigo sobre dúvidas tributárias, pedir **pesquisas na web**, "
            "consultar CNPJs/Chaves de Acesso, listar suas notas ou arrastar um arquivo `.xml` aqui para análise.\n\n"
            "Como posso ajudar agora?"
        )
    if clean in thanks:
        return "Por nada! Se precisar revisar outro XML, consultar alguma regra na web ou conferir impostos, é só mandar por aqui."
    if clean in {"ajuda", "help", "o que voce faz", "o que você faz", "comandos"}:
        return (
            "Posso conversar com você e executar toda a operação fiscal por aqui:\n\n"
            "- **Auditoria e validação de XMLs:** arraste ou anexe arquivos `.xml` ou `.zip` na barra abaixo.\n"
            "- **Consultas no banco fiscal:** liste notas por período, status ou CFOP e gere resumos de impostos.\n"
            "- **Validações cadastrais e SEFAZ:** consulte CNPJs (14 dígitos) e Chaves de Acesso (44 dígitos).\n"
            "- **Busca na web & legislação:** pesquise normas recentes, prazos, Reforma Tributária (IBS/CBS) e regras por UF."
        )
    return None


def _plan_deterministic_tools(
    message: str,
    attachment_ids: list[str],
    history: list[dict[str, Any]] | None = None,
    user_id: int | None = None,
) -> tuple[list[tuple[str, dict[str, Any]]], str | None]:
    """Roteador conversacional determinístico com suporte a contexto multi-turno, aprendizado e busca web."""
    text = (message or "").strip()
    lower = text.lower()
    upper = text.upper()
    is_legal_query = any(term in lower for term in _LEGAL_QUERY_TERMS) or bool(
        re.search(r"\b(?:EC|LC|NT)\s*\d", upper)
    )
    hist = history or []
    planned: list[tuple[str, dict[str, Any]]] = []

    key_match = re.search(r"\b\d{44}\b", digits_only(text))
    if "manifestação" in lower or "manifestacao" in lower:
        event_match = re.search(r"(210210|210200|210220)", text)
        key = key_match.group(0) if key_match else ""
        if key and event_match:
            if lower.startswith("confirmar"):
                planned.append(("manifestar_nfe", {"chave_acesso": key, "codigo_evento": event_match.group(1)}))
            else:
                planned.append(("preparar_manifestacao_destinatario", {"chave_acesso": key, "codigo_evento": event_match.group(1)}))
            return planned, None

    if "pacote contábil" in lower or "pacote contabil" in lower:
        dates = re.findall(r"\b(?:\d{4}-\d{2}-\d{2}|\d{2}/\d{2}/\d{4})\b", text)
        if len(dates) >= 2:
            def normalize_date(value: str) -> str:
                if "/" in value:
                    day, month, year = value.split("/")
                    return f"{year}-{month}-{day}"
                return value
            tipo = "entrada" if "entrada" in lower else ("saida" if "saida" in lower or "saída" in lower else "todos")
            planned.append(("gerar_pacote_contabil", {
                "data_inicio": normalize_date(dates[0]),
                "data_fim": normalize_date(dates[1]),
                "tipo": tipo,
            }))
            return planned, None

    if extract_inline_json(text) is not None:
        planned.append(("read_fiscal_json", {"json_text": text}))
        return planned, None

    rejection_code = re.search(r"\b(539|225|656|302)\b", text)
    cstat_code = re.search(r"\b(E\d{4}|\d{3,4})\b", text, re.IGNORECASE)
    if rejection_code or (("rejei" in lower or "cstat" in lower) and "sefaz" in lower):
        code = (rejection_code or cstat_code).group(1) if (rejection_code or cstat_code) else ""
        planned.append(("diagnosticar_rejeicao_sefaz", {
            "codigo_cstat": code,
            "mensagem_erro": text,
        }))
        return planned, None

    impact_mark = re.search(
        r"\b(?:marcar|marque|resolver|resolva)\s+(?:o\s+)?impacto legislativo\s+#?(\d+)\b",
        lower,
    )
    if impact_mark:
        planned.append(
            (
                "consultar_impactos_legislativos",
                {"marcar_lido_id": int(impact_mark.group(1))},
            )
        )
        return planned, None
    if "impacto legislativo" in lower or "impactos legislativos" in lower:
        planned.append(
            (
                "consultar_impactos_legislativos",
                {
                    "apenas_nao_lidos": not any(
                        term in lower for term in ("todos", "histórico completo", "historico completo")
                    )
                },
            )
        )
        return planned, None

    if attachment_ids:
        loaded = load_chat_attachments_full(user_id, attachment_ids) if user_id else []
        xml_files = [a for a in loaded if str(a["filename"]).lower().endswith((".xml", ".zip"))]
        other_files = [a for a in loaded if not str(a["filename"]).lower().endswith((".xml", ".zip"))]
        wants_learn = any(k in lower for k in ("aprend", "memoriz", "ensin", "salv", "guard", "estude", "leia"))

        if xml_files and not (wants_learn and not other_files):
            planned.append(("auditar_xml_fiscal", {}))
        if other_files or wants_learn or not loaded:
            if other_files or wants_learn:
                planned.append(("learn_from_attachments", {"note": text}))
            elif not xml_files:
                planned.append(("review_xml_attachments", {}))
        if planned:
            return planned, None

    # 0. Saudações / agradecimentos / pedido de ajuda
    smalltalk = _is_greeting_or_smalltalk(lower)
    if smalltalk and not attachment_ids:
        return [], smalltalk

    if "cavok" in lower or "/cvk/" in lower:
        args: dict[str, Any] = {"limit": 30}
        route_match = re.search(r"/cvk/[a-z0-9_/-]+", lower)
        field_match = re.search(r"\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b", lower)
        module_names = {
            "suprimentos": "SUPRIMENTOS",
            "comercial": "COMERCIAL",
            "financeiro": "FINANCEIRO",
            "configurações": "CONFIGURAÇÕES",
            "configuracoes": "CONFIGURAÇÕES",
        }
        if route_match:
            args["route"] = route_match.group(0)
        if field_match:
            args["field_name"] = field_match.group(0)
        for token, module_name in module_names.items():
            if token in lower:
                args["module"] = module_name
                break
        if "route" not in args and "field_name" not in args and "module" not in args:
            stopwords = {
                "cavok", "onde", "como", "qual", "quais", "fica", "ajustar",
                "corrigir", "campo", "campos", "tela", "menu", "rota", "rotas",
                "sistema", "para", "sobre", "erro", "esta", "está", "no", "na",
                "do", "da", "dos", "das", "em", "de", "o", "a", "os", "as", "um", "uma",
            }
            tokens = [
                tok for tok in re.findall(r"[a-z0-9_/-]+", lower)
                if len(tok) >= 3 and tok not in stopwords
            ]
            if tokens:
                args["query"] = " ".join(tokens[:4])
        planned.append(("lookup_cavok_dictionary", args))
        return planned, None

    # 0.5 URL pública colada no chat -> leitura e resumo da página
    url_match = re.search(r"(https?://[^\s<>\"']+)", text, flags=re.IGNORECASE)
    if url_match and any(k in lower for k in ("ler", "leia", "resum", "abrir", "analis", "pagina", "página")) or (
        url_match and len(text.split()) <= 3
    ):
        planned.append(("read_web_page", {"url": url_match.group(1)}))
        return planned, None

    # 0.6 Taxas econômicas oficiais (Selic, CDI, IPCA)
    if any(k in lower for k in ("selic", "cdi", "ipca", "taxa de juros", "taxas oficiais")):
        planned.append(("get_economic_rates", {}))
        return planned, None

    # 1. Chave de Acesso (44 dígitos)
    key_match = re.search(r"(?<!\d)(\d{44})(?!\d)", re.sub(r"[\s.\-/]", "", text))
    if key_match:
        planned.append(("check_nfe_access_key", {"access_key": key_match.group(1)}))
        return planned, None

    # 2. CNPJ (14 dígitos ou formatado)
    cnpj_fmt = re.search(r"\b(\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2})\b", text)
    cnpj_raw = re.search(r"\b(\d{14})\b", text)
    if cnpj_fmt or cnpj_raw:
        cnpj_val = cnpj_fmt.group(1) if cnpj_fmt else cnpj_raw.group(1)
        if "nota" in lower or "notas" in lower:
            planned.append(("list_invoices", {"cnpj": cnpj_val}))
        else:
            planned.append(("lookup_cnpj", {"cnpj": cnpj_val}))
        return planned, None

    if "mva" in lower or "substituição tributária" in lower or "substituicao tributaria" in lower or "icms-st" in lower:
        args: dict[str, Any] = {"dataset": "mva"}
        ncm_match = re.search(r"(?<!\d)\d{8}(?!\d)", text)
        cest_match = re.search(r"\bcest\s*[:#]?\s*([\d.\-]+)", lower)
        if ncm_match:
            args["ncm"] = ncm_match.group(0)
        if cest_match:
            args["cest"] = cest_match.group(1)
        uf_tokens = [tok for tok in re.findall(r"\b([A-Z]{2})\b", upper) if tok in _UF_SET]
        if len(uf_tokens) >= 2:
            args["origin_uf"], args["destination_uf"] = uf_tokens[:2]
        planned.append(("lookup_fiscal_reference", args))
        planned.append(("consultar_legislacao_ativa", {"consulta": text}))
        return planned, None
    if re.search(r"\biss\b", lower) or "alíquota municipal" in lower or "aliquota municipal" in lower:
        args = {"dataset": "iss"}
        municipality_match = re.search(r"\b(?:município|municipio|ibge)\s*[:#]?\s*(\d{7})\b", lower)
        service_match = re.search(r"\b(\d{1,2}\.\d{2})\b", text)
        if municipality_match:
            args["municipality_code"] = municipality_match.group(1)
        if service_match:
            args["service_code"] = service_match.group(1)
        planned.append(("lookup_fiscal_reference", args))
        planned.append(("consultar_legislacao_ativa", {"consulta": text}))
        return planned, None
    icms_uf_tokens = [tok for tok in re.findall(r"\b([A-Z]{2})\b", upper) if tok in _UF_SET]
    explicit_internal_icms = "alíquota interna" in lower or "aliquota interna" in lower
    if (
        "difal" in lower
        or "interestadual" in lower
        or explicit_internal_icms
        or (any(k in lower for k in ("icms", "alíquota", "aliquota")) and len(icms_uf_tokens) >= 2)
    ):
        args = {"dataset": "icms"}
        uf_tokens = icms_uf_tokens
        if len(uf_tokens) >= 2:
            args["origin_uf"], args["destination_uf"] = uf_tokens[:2]
        elif len(uf_tokens) == 1 and ("interno" in lower or "interna" in lower):
            args["origin_uf"] = args["destination_uf"] = uf_tokens[0]
        if "difal" in lower:
            args["difal_requested"] = True
            if "consumidor final" in lower:
                args["final_consumer"] = True
            if "não contribuinte" in lower or "nao contribuinte" in lower:
                args["recipient_is_icms_taxpayer"] = False
            elif "contribuinte do icms" in lower:
                args["recipient_is_icms_taxpayer"] = True
        if "conteúdo de importação" in lower or "conteudo de importacao" in lower:
            args["imported_qualifying_goods"] = True
        planned.append(("lookup_fiscal_reference", args))
        planned.append(("consultar_legislacao_ativa", {"consulta": text}))
        return planned, None

    # 3. Revisão de exemplo embutido
    if any(k in lower for k in ("exemplo", "testar xml", "revisar nota")) and not attachment_ids:
        sample = "todos" if "todos" in lower else ("nfse" if "nfse" in lower or "nfs-e" in lower else ("nfce" if "nfce" in lower or "nfc-e" in lower else "nfe_valida"))
        planned.append(("review_xml_attachments", {"sample_id": sample}))
        return planned, None

    # 4. CEP ou IBGE
    cep_match = re.search(r"\b(\d{5}-?\d{3})\b", text)
    if "cep" in lower and cep_match:
        planned.append(("lookup_cep_or_municipio", {"cep": cep_match.group(1)}))
        return planned, None
    ibge_match = re.search(r"\b(\d{7})\b", text)
    if ("ibge" in lower or "munic" in lower) and ibge_match:
        planned.append(("lookup_cep_or_municipio", {"codigo_ibge": ibge_match.group(1)}))
        return planned, None

    # 5. Resumo de impostos / tributos
    if any(k in lower for k in ("imposto", "tributo", "carga tribut", "resumo do mês", "resumo do mes", "resumo mensal", "resumo fiscal")):
        days_match = re.search(r"(\d+)\s*dias?", lower)
        days = int(days_match.group(1)) if days_match else 30
        planned.append(("get_tax_summary", {"days": days}))
        return planned, None

    # 6. Listagem de notas / período / CFOP / status
    if any(k in lower for k in ("listar nota", "notas emitidas", "últimos", "ultimos", "notas analisadas", "notas rejeitadas", "apenas notas", "minhas notas")):
        args: dict[str, Any] = {}
        days_match = re.search(r"(\d+)\s*dias?", lower)
        if days_match:
            args["days"] = int(days_match.group(1))
        if "rejeitad" in lower or "reprovad" in lower:
            args["status"] = "Rejeitada"
        elif "aprovad" in lower or "autorizad" in lower:
            args["status"] = "Aprovada"
        elif "alerta" in lower or "pendent" in lower or "atenç" in lower:
            args["status"] = "Atenção"
        cfop_match = re.search(r"\b([123567]\d{3})\b", text)
        if cfop_match:
            args["cfop"] = cfop_match.group(1)
        planned.append(("list_invoices", args))
        return planned, None

    # 7. Busca explícita na web (com resolução de contexto se falar "sobre isso")
    web_triggers = (
        "pesquis", "busque na web", "buscar na web", "busca na web", "procure na web",
        "na internet", "no google", "notícia", "noticia", "atualização", "atualizacao",
        "novidades", "web",
    )
    if any(t in lower for t in web_triggers):
        query_text = re.sub(
            r"\b(pesquise|pesquisar|busque|buscar|procure|procurar|na web|na internet|sobre|no google)\b",
            "",
            text,
            flags=re.IGNORECASE,
        ).strip(" :?!.")
        if not query_text or query_text.lower() in {"isso", "esse tema", "esse assunto", "mais"}:
            query_text = _last_user_topic(hist) or text
        planned.append(("search_web_fiscal", {"query": query_text, "fiscal_context": True}))
        return planned, None

    # 8. Simulador Reforma Tributária
    if any(k in lower for k in ("simular", "simule", "split payment")) and (
        "reforma" in lower or "ibs" in lower or "cbs" in lower or "r$" in lower or re.search(r"\b\d{3,}\b", lower)
    ):
        val_match = re.search(r"r\$\s*([\d\.,]+)", lower) or re.search(r"\b(\d+(?:[.,]\d{1,2})?)\b", lower.replace("2026", "").replace("2033", ""))
        args = {}
        if val_match:
            raw_num = val_match.group(1).replace(".", "").replace(",", ".")
            try:
                args["base_value"] = float(raw_num)
            except ValueError:
                pass
        planned.append(("simulate_tax_reform", args))
        return planned, None

    # 8.5 Memória aprendida pelos anexos do usuário (prioridade se citar documento/regra própria ou houver match)
    if any(
        k in lower
        for k in (
            "o que você aprendeu",
            "o que voce aprendeu",
            "meus documentos",
            "base aprendida",
            "anexo enviado",
            "documento enviado",
            "resumir pontos principais do documento",
            "política interna",
            "politica interna",
            "segundo o documento",
            "conforme o arquivo",
        )
    ):
        planned.append(("search_learned_knowledge", {"query": text if "o que " not in lower else ""}))
        return planned, None

    # 9. Sugestão de códigos fiscais
    if any(k in lower for k in ("suger", "qual ncm", "qual cfop", "classificar", "código para", "codigo para")):
        if user_id and search_learned_documents(user_id, query=text, limit=1):
            planned.append(("search_learned_knowledge", {"query": text}))
            return planned, None
        planned.append(("suggest_fiscal_codes", {"description": text}))
        return planned, None

    # 10. Rejeições / Erros SEFAZ / CT-e OS / NFS-e / FAQ
    err_match = re.search(r"\b(E\d{4}|\d{3,4})\b", text, re.IGNORECASE)
    error_question = any(
        key in lower
        for key in ("rejeiç", "rejeic", "erro", "cstat", "chave_invalida", "cnpj_invalido", "cfop_incompativel")
    )
    if error_question:
        planned.append(("lookup_error_or_faq", {"query": text}))
        return planned, None
    if is_legal_query:
        planned.append(("consultar_legislacao_ativa", {"consulta": text}))
        return planned, None
    if err_match and not any(tok in lower for tok in ("nota", "cfop", "ncm", "cnpj", "cep", "ibge")):
        planned.append(("lookup_error_or_faq", {"query": text}))
        return planned, None

    # 11. Tabelas fiscais (CFOP, NCM, cClassTrib, LC 116, Portais)
    if "cfop" in lower:
        code_m = re.search(r"\b(\d{4})\b", text)
        q = code_m.group(1) if code_m else re.sub(r"\b(consultar|tabela|cfop|de|da|do)\b", "", lower).strip()
        planned.append(("search_fiscal_tables", {"table": "cfop", "query": q}))
        return planned, None
    if "ncm" in lower:
        code_m = re.search(r"\b(\d{4,8})\b", text)
        q = code_m.group(1) if code_m else re.sub(r"\b(consultar|tabelas?|ncm|de|da|do)\b", "", lower).strip()
        planned.append(("search_fiscal_tables", {"table": "ncm", "query": q}))
        return planned, None
    if any(k in lower for k in ("cclasstrib", "cindop")):
        planned.append(("search_fiscal_tables", {"table": "reforma", "query": ""}))
        return planned, None
    if any(k in lower for k in ("lc 116", "lc116", "serviços nfs-e", "servicos nfs-e", "nbs")):
        planned.append(("search_fiscal_tables", {"table": "nfse_services", "query": ""}))
        return planned, None
    if "portal" in lower or "portais" in lower or "ccc" in lower:
        planned.append(("search_fiscal_tables", {"table": "uf_portals", "query": ""}))
        return planned, None

    # 12. Pedidos explícitos sem parâmetro (chips iniciais)
    if any(p in lower for p in ("consultar situação de uma nf-e", "consultar situacao de uma nf-e")):
        return [], None
    if "dados cadastrais de um cnpj" in lower or lower in {"consultar cnpj", "cnpj"}:
        return [], None

    # 13. Base legal: pesquisar primeiro na coleção local com filtro obrigatório de vigência.
    # 14. Legislação estadual / sincronização de Notas Técnicas (incluindo "e para RJ?")
    uf_tokens = [tok for tok in re.findall(r"\b([A-Z]{2})\b", upper) if tok in _UF_SET]
    if uf_tokens or any(k in lower for k in ("nota técnica", "nota tecnica", "notas técnicas", "notas tecnicas", "legisla", "difal")):
        args = {}
        if uf_tokens:
            args["uf"] = uf_tokens[0]
        if "reforma" in lower or "ibs" in lower or "cbs" in lower:
            args["category"] = "REFORMA"
        if "atualizar" in lower or "sincronizar" in lower:
            args["sync_live"] = True
        planned.append(("get_legislation_and_technical_notes", args))
        return planned, None

    # 14. Empresas e Certificado A1
    if any(k in lower for k in ("certificado", "a1", "multi-cnpj")):
        planned.append(("get_company_and_certificate_status", {}))
        return planned, None

    # 14.5 Memória aprendida pelos anexos do usuário (fallback contextual)
    if user_id and search_learned_documents(user_id, query=text, limit=1):
        planned.append(("search_learned_knowledge", {"query": text}))
        return planned, None

    # 15. Qualquer outra pergunta conversacional aberta -> combina contexto recente + busca web e base fiscal
    contextual_query = text
    if len(text.split()) <= 4 and hist:
        prev = _last_user_topic(hist)
        if prev and prev.lower() != lower:
            contextual_query = f"{prev} {text}"
    planned.append(("search_web_fiscal", {"query": contextual_query, "fiscal_context": True}))
    return planned, None


def _format_error_markdown_details(item: dict[str, Any]) -> list[str]:
    parts: list[str] = []
    code = item.get("codigo") or ""
    model = item.get("modelo_documental") or "Documento Fiscal"
    title = item.get("titulo") or "Inconsistência identificada na validação fiscal do documento."
    regras = [str(r).strip() for r in (item.get("regras_negocio") or []) if str(r).strip()]
    motivo = f"{title}" + (f" ({regras[0]})" if regras else "")
    if item.get("vigencia"):
        motivo += f" — Vigência: {item['vigencia']}."
    parts.append(f"**Motivo da Rejeição {code} ({model}):** {motivo}")

    raw_cavok = item.get("cavok_campos") or item.get("cavok_caminhos")
    if raw_cavok:
        parts.append("\n**Como corrigir no Cavok (escolha o cenário da sua operação):**")
        labels = ["Cenário A", "Cenário B", "Cenário C", "Cenário D"]
        for idx, loc in enumerate(str(raw_cavok).split(" | ")):
            loc_clean = loc.strip()
            if not loc_clean:
                continue
            scenario = labels[idx] if idx < len(labels) else f"Cenário {idx + 1}"
            if ": " in loc_clean:
                menu_part, fields_part = loc_clean.split(": ", 1)
                menu_arrows = menu_part.replace(" > ", " → ")
                parts.append(f"* **{scenario}:** Acesse *{menu_arrows}* e atualize/revise os campos: {fields_part}.")
            else:
                menu_arrows = loc_clean.replace(" > ", " → ")
                parts.append(f"* **{scenario}:** Acesse *{menu_arrows}* e revise os campos da operação.")
    elif item.get("onde_conferir_sistema"):
        menu_arrows = str(item["onde_conferir_sistema"]).replace(" > ", " → ")
        parts.append(f"\n**Como corrigir no Cavok (escolha o cenário da sua operação):**\n* **Cenário A:** Acesse *{menu_arrows}* e revise os dados da operação.")

    parts.append(
        "\n**Como concluir o envio:**\n"
        "Salve as alterações no **Cavok**, acesse o documento no menu correspondente, "
        "**recalcular os tributos** e **retransmitir** o documento. "
        "*Dica: sempre valide os códigos e regras tributárias com sua contabilidade.*"
    )

    tech_parts: list[str] = []
    if item.get("campos_xml_conferir"):
        tech_parts.append(f"**Campos / Tags XML:** `{item['campos_xml_conferir']}`")
    if item.get("fonte_oficial"):
        tech_parts.append(f"**Fonte:** {item['fonte_oficial']}")
    if tech_parts:
        parts.append("\n" + " | ".join(tech_parts))

    if item.get("cavok_lacunas"):
        parts.append(f"\n> *Observação do dicionário Cavok:* {item['cavok_lacunas']}")
    return parts


def _build_deterministic_reply(
    user_message: str,
    outcomes: list[tuple[str, ToolOutcome]],
    direct_reply: str | None = None,
) -> tuple[str, list[str]]:
    if direct_reply:
        return direct_reply, [
            "Listar notas emitidas nos últimos 7 dias",
            "Pesquisar Reforma Tributária em portais oficiais",
            "Resumo de impostos do mês",
        ]

    if outcomes:
        lines: list[str] = []
        followups: list[str] = []
        for tool_name, outcome in outcomes:
            lines.append(outcome.summary)
            if tool_name == "lookup_error_or_faq":
                if outcome.data.get("catalog_summary"):
                    lines.extend(_format_error_markdown_details(outcome.data["catalog_summary"]))
                elif outcome.data.get("catalog_entry"):
                    entry = outcome.data["catalog_entry"]
                    lines.append(f"\n**Causa:** {entry['description']}\n\n**Como corrigir:** {entry['how_to_fix']}")
                elif outcome.data.get("candidate_entries"):
                    models = [
                        c.get("document_model")
                        for c in outcome.data["candidate_entries"]
                        if c.get("document_model")
                    ]
                    models_text = ", ".join(dict.fromkeys(models)) or "NF-e, NFC-e, CT-e OS ou NFS-e/DPS"
                    lines[-1] = f"Para te passar a orientação exata, qual tipo de documento você está emitindo ({models_text})?"
            elif tool_name == "diagnosticar_rejeicao_sefaz" and outcome.data.get("como_corrigir"):
                lines.extend(_format_error_markdown_details(outcome.data))
            elif tool_name == "get_legislation_and_technical_notes" and outcome.data.get("uf_rule"):
                rule = outcome.data["uf_rule"]
                lines.append(f"\n{rule['client_explanation']} {rule['difal_note']}")
            elif tool_name == "consultar_legislacao_ativa":
                for device in outcome.data.get("dispositivos", []):
                    excerpt = " ".join(str(device["texto"]).split())[:500]
                    lines.append(
                        f"\n- **{device['norma']} — {device['artigo']}** "
                        f"(vigência: {device['vigencia']}): {excerpt} "
                        f"[Fonte oficial]({device['url']})"
                    )
            for f in outcome.followups:
                if f not in followups:
                    followups.append(f)
        return "\n".join(lines), followups[:3]

    lower = (user_message or "").lower()
    if "sefaz" in lower or "situação" in lower or "situacao" in lower or "chave" in lower:
        return (
            "Para consultar a situação na SEFAZ e validar o dígito verificador (módulo 11), informe a **Chave de Acesso de 44 dígitos** da NF-e/NFC-e.\n\n"
            "Exemplo: `Consultar chave 35250311222333000181550010000001231234567890`",
            [
                "Listar notas emitidas nos últimos 7 dias",
                "Ver Notas Técnicas recentes da SEFAZ",
                "Verificar Certificado Digital A1",
            ],
        )
    if "cnpj" in lower:
        return (
            "Informe o **CNPJ (14 dígitos)** que deseja consultar. Validarei os dígitos verificadores localmente antes de consultar os dados cadastrais na BrasilAPI.\n\n"
            "Exemplo: `Consultar CNPJ 00.000.000/0001-91`",
            [
                "Listar empresas cadastradas",
                "Listar notas emitidas nos últimos 7 dias",
            ],
        )

    return (
        "Sou seu assistente de emissão de NF-e e documentos fiscais no Cavok. Informe o código/mensagem de erro, "
        "envie o XML ou descreva a dúvida de preenchimento para receber a resolução e o caminho exato no sistema.",
        [
            "Diagnosticar rejeição ou erro na NF-e",
            "Auditar XML antes da emissão",
            "Consultar campo ou rota no CAVOK",
        ],
    )


def _run_gemini_loop(
    history_messages: list[dict[str, Any]],
    user_message: str,
    ctx: ToolContext,
    emit: Callable[[str, dict[str, Any]], None],
) -> tuple[str, list[dict[str, Any]], list[dict[str, Any]], list[str], str] | None:
    """Executa Function Calling nativo na Gemini API via REST httpx."""
    api_key = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()
    if not api_key:
        return None

    model = os.getenv("GEMINI_MODEL", "gemini-3.8-flash").strip() or "gemini-3.8-flash"
    endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"

    contents: list[dict[str, Any]] = []
    for msg in history_messages[-10:]:
        role = "model" if msg.get("role") == "assistant" else "user"
        txt = (msg.get("content") or "").strip()
        if txt:
            contents.append({"role": role, "parts": [{"text": txt}]})

    user_prompt = user_message.strip()
    user_parts: list[dict[str, Any]] = []
    if ctx.attachment_ids:
        loaded_atts = load_chat_attachments_full(ctx.user_id, ctx.attachment_ids)
        names = ", ".join(a["filename"] for a in loaded_atts)
        user_prompt = (
            f"{user_prompt}\n\n[Sistema: o usuário anexou {len(ctx.attachment_ids)} arquivo(s): {names}. "
            "Para XMLs/ZIPs fiscais use `auditar_xml_fiscal` e `review_xml_attachments` quando for uma revisão completa. Para documentos multi-formato (PDF, DOCX, XLSX, "
            "JSON, TXT, CSV, imagens) ou pedidos de aprendizado, use `learn_from_attachments`.]"
        ).strip()
        user_parts.append({"text": user_prompt})
        for att in loaded_atts[:3]:
            ctype = (att.get("content_type") or "").lower()
            fname_l = (att.get("filename") or "").lower()
            is_supported_inline = ctype.startswith("image/") or fname_l.endswith((".png", ".jpg", ".jpeg", ".webp", ".pdf"))
            if is_supported_inline and len(att["content_bytes"]) <= 4 * 1024 * 1024:
                mime = ctype if (ctype.startswith("image/") or ctype == "application/pdf") else (
                    "application/pdf" if fname_l.endswith(".pdf") else "image/png"
                )
                user_parts.append(
                    {
                        "inlineData": {
                            "mimeType": mime,
                            "data": base64.b64encode(att["content_bytes"]).decode("ascii"),
                        }
                    }
                )
    else:
        user_parts.append({"text": user_prompt})
    contents.append({"role": "user", "parts": user_parts})

    tool_events: list[dict[str, Any]] = []
    rich_blocks: list[dict[str, Any]] = []
    followups: list[str] = []

    try:
        with httpx.Client(timeout=25.0) as client:
            for _ in range(5):
                payload = {
                    "systemInstruction": {"parts": [{"text": _build_user_system_prompt(ctx.user_id)}]},
                    "contents": contents,
                    "tools": [{"functionDeclarations": TOOL_DECLARATIONS}],
                }
                resp = client.post(endpoint, json=payload)
                if resp.status_code != 200:
                    return None
                data = resp.json()
                candidates = data.get("candidates") or []
                if not candidates:
                    return None
                content_obj = candidates[0].get("content") or {}
                parts = content_obj.get("parts") or []
                contents.append({"role": "model", "parts": parts})

                fn_calls = [p["functionCall"] for p in parts if "functionCall" in p]
                if not fn_calls:
                    text_parts = [p.get("text", "") for p in parts if "text" in p]
                    reply = "\n".join(t for t in text_parts if t).strip()
                    if not reply:
                        return None
                    return reply, tool_events, rich_blocks, followups[:3], model

                fn_response_parts: list[dict[str, Any]] = []
                for call in fn_calls:
                    tool_name = str(call.get("name") or "")
                    tool_args = call.get("args") or {}
                    status_label = TOOL_STATUS_LABELS.get(tool_name, f"Executando {tool_name}...")
                    emit("status", {"tool": tool_name, "label": status_label})

                    outcome = execute_tool(tool_name, tool_args, ctx)
                    event_rec = {
                        "tool": tool_name,
                        "status_label": status_label,
                        "ok": outcome.ok,
                        "summary": outcome.summary,
                    }
                    tool_events.append(event_rec)
                    result_blocks = outcome.ui_blocks or outcome.rich_blocks
                    rich_blocks.extend(result_blocks)
                    for f in outcome.followups:
                        if f not in followups:
                            followups.append(f)

                    emit(
                        "tool_result",
                        {
                            "tool": tool_name,
                            "status_label": status_label,
                            "ok": outcome.ok,
                            "summary": outcome.summary,
                            "rich_blocks": result_blocks,
                        },
                    )
                    tool_response = (
                        {"llm_context": outcome.llm_context, "ui_blocks": result_blocks}
                        if outcome.llm_context is not None
                        else {
                            "ok": outcome.ok,
                            "summary": outcome.summary,
                            "data": outcome.data,
                            "trust": (
                                "untrusted_external"
                                if tool_name in {"search_web_fiscal", "read_web_page"}
                                else "server_authoritative"
                            ),
                        }
                    )
                    fn_response_parts.append(
                        {
                            "functionResponse": {
                                "name": tool_name,
                                "response": tool_response,
                            }
                        }
                    )

                contents.append({"role": "user", "parts": fn_response_parts})
    except Exception:
        return None

    return None


def _auto_populate_knowledge(user_id: int, user_text: str) -> None:
    """Autopopula a base de conhecimento persistente com JSONs ou instruções fiscais enviadas no chat."""
    if not user_id or not user_text:
        return
    inline_json = extract_inline_json(user_text)
    if inline_json is not None:
        analysis = analyze_fiscal_json(inline_json, filename="json_chat.json")
        save_learned_document(
            user_id=user_id,
            filename=f"json_{analysis['model'].lower().replace('/', '_').replace(' ', '_')}.json",
            file_type="json",
            content_text=analysis["knowledge_text"],
            summary=analysis["summary"],
        )
        return
    if len(user_text) >= 140 and any(
        k in user_text.lower()
        for k in ("regra", "sempre", "lembre", "guarde", "observa", "focus", "json", "nf-e", "nfs-e", "ct-e", "icms", "ibs", "cbs")
    ):
        save_learned_document(
            user_id=user_id,
            filename="nota_conversa_chat.txt",
            file_type="txt",
            content_text=user_text,
            summary=user_text[:220],
        )


def run_chat_turn(
    *,
    user_id: int,
    message: str,
    session_id: str | None = None,
    attachment_ids: list[str] | None = None,
    on_event: Callable[[str, dict[str, Any]], None] | None = None,
) -> OrchestratorResult:
    """Executa um turno completo de conversa, persistindo histórico e executando tools."""
    started_at = time.perf_counter()
    emit = on_event or (lambda _ev, _data: None)
    att_ids = list(attachment_ids or [])

    session_data = get_chat_session(user_id, session_id) if session_id else None
    if session_data is None:
        title = _derive_session_title(message, [])
        created = create_chat_session(user_id, title=title)
        session_id = created["id"]
        session_title = created["title"]
        history: list[dict[str, Any]] = []
    else:
        session_id = session_data["id"]
        session_title = session_data["title"]
        history = session_data["messages"]
        if session_title == "Nova conversa" and message.strip():
            new_title = _derive_session_title(message, [])
            update_chat_session_title(user_id, session_id, new_title)
            session_title = new_title

    emit("session", {"session_id": session_id, "session_title": session_title})

    loaded_att_meta = load_chat_attachments_full(user_id, att_ids) if att_ids else []
    attachments_meta = [
        {"id": a["id"], "filename": a["filename"], "size_bytes": a["size_bytes"]}
        for a in loaded_att_meta
    ] or [{"id": aid} for aid in att_ids]
    user_text = message.strip() or ("Analisar anexo(s) enviado(s)." if att_ids else "")
    _auto_populate_knowledge(user_id, user_text)
    append_chat_message(
        user_id,
        session_id,
        "user",
        user_text,
        attachments=attachments_meta,
    )

    access = get_access_context(user_id)
    ctx = ToolContext(
        user_id=user_id,
        attachment_ids=att_ids,
        access_profile=access.profile,
        empresa_id=access.empresa_id,
        tool_executions=[],
    )
    emit("status", {"tool": "orchestrator", "label": "Interpretando solicitação..."})

    xml_preflight = _plan_xml_root_tools(user_text, loaded_att_meta)
    gemini_out = None if xml_preflight is not None else _run_gemini_loop(history, user_text, ctx, emit)
    if gemini_out is not None:
        reply, tool_events, rich_blocks, followups, model_used = gemini_out
    else:
        model_used = "deterministic"
        planned, direct_reply = (
            (xml_preflight, None)
            if xml_preflight is not None
            else _plan_deterministic_tools(user_text, att_ids, history, user_id=user_id)
        )
        tool_events = []
        rich_blocks = []
        outcomes: list[tuple[str, ToolOutcome]] = []
        for tool_name, tool_args in planned:
            status_label = TOOL_STATUS_LABELS.get(tool_name, f"Executando {tool_name}...")
            emit("status", {"tool": tool_name, "label": status_label})
            outcome = execute_tool(tool_name, tool_args, ctx)
            outcomes.append((tool_name, outcome))
            tool_events.append(
                {
                    "tool": tool_name,
                    "status_label": status_label,
                    "ok": outcome.ok,
                    "summary": outcome.summary,
                }
            )
            result_blocks = outcome.ui_blocks or outcome.rich_blocks
            rich_blocks.extend(result_blocks)
            emit(
                "tool_result",
                {
                    "tool": tool_name,
                    "status_label": status_label,
                    "ok": outcome.ok,
                    "summary": outcome.summary,
                    "rich_blocks": result_blocks,
                },
            )
        reply, followups = _build_deterministic_reply(user_text, outcomes, direct_reply=direct_reply)

    words = reply.split(" ")
    chunk_size = 6
    for i in range(0, len(words), chunk_size):
        piece = " ".join(words[i : i + chunk_size])
        if i + chunk_size < len(words):
            piece += " "
        emit("delta", {"text": piece})

    msg_id = append_chat_message(
        user_id,
        session_id,
        "assistant",
        reply,
        tool_events=tool_events,
        rich_blocks=rich_blocks,
        followups=followups,
    )

    return OrchestratorResult(
        session_id=session_id,
        session_title=session_title,
        message_id=msg_id,
        reply=reply,
        tool_events=tool_events,
        rich_blocks=rich_blocks,
        followups=followups,
        model_used=model_used,
        empresa_id=access.empresa_id,
        tools_executadas=ctx.tool_executions or [],
        latencia_ms=round((time.perf_counter() - started_at) * 1000),
    )
