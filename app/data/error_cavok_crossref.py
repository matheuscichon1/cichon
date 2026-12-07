"""Deterministic cross-referencing between fiscal error spreadsheets and the CAVOK TXT data dictionary."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import re
import unicodedata
from typing import Any

from app.data.cavok_dictionary import load_cavok_dictionary


def _norm(value: Any) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    without_marks = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", without_marks).lower().strip()


@dataclass(frozen=True)
class _TargetSpec:
    route: str
    table: str
    fields: tuple[str, ...]


@dataclass(frozen=True)
class _TopicRule:
    id: str
    models: frozenset[str] | None
    patterns: tuple[str, ...]
    targets: tuple[_TargetSpec, ...]
    gap_note: str | None = None
    technical_only: bool = False


_TOPIC_RULES: tuple[_TopicRule, ...] = (
    # --- NFC-e exclusiva (sem rota no dicionário TXT) ---
    _TopicRule(
        id="nfce_sem_rota_txt",
        models=frozenset({"NFC-E"}),
        patterns=(r".*",),
        targets=(
            _TargetSpec(
                "/cvk/config/sede/",
                "Tabela Principal",
                ("cnpj", "regime_tributario", "certificado", "id_focusnfe", "token_focusnfe_prod"),
            ),
        ),
        gap_note="O dicionário TXT do CAVOK não possui rota para NFC-e (modelo 65) nem parâmetros de QR Code/CSC.",
        technical_only=True,
    ),
    # --- NF-e / NF-e+NFC-e ---
    _TopicRule(
        id="nfe_ibscbs_reforma",
        models=frozenset({"NF-E", "NF-E/NFC-E"}),
        patterns=(
            r"\bibs\b", r"\bcbs\b", r"\bibscbs\b", r"\bgibscbs\b", r"\bgibsuf\b",
            r"\bgibsmun\b", r"\bgcbs\b", r"\bcclasstrib\b", r"\bgtribregular\b",
            r"\bgcompragov\b", r"\bgdif\b", r"\bvnftot\b", r"\bibscbstot\b",
            r"reforma tributaria",
        ),
        targets=(
            _TargetSpec(
                "/cvk/contabil/tabela2/",
                "Relacionada - IBS CBS",
                ("classificacao_tributaria", "cbs_aliquota", "ibs_uf_aliquota", "ibs_mun_aliquota"),
            ),
            _TargetSpec(
                "/cvk/contabil/tabela2/",
                "Relacionada - IBS CBS Regular",
                ("classificacao_tributaria", "cbs_aliquota", "ibs_uf_aliquota", "ibs_mun_aliquota"),
            ),
            _TargetSpec(
                "/cvk/contabil/nfe/",
                "Tabela Principal",
                (
                    "ibs_cbs_base_calculo",
                    "ibs_uf_valor_total",
                    "ibs_uf_valor_total_diferimento",
                    "ibs_uf_valor_total_devolucao",
                    "ibs_mun_valor_total",
                    "ibs_mun_valor_total_diferimento",
                    "ibs_mun_valor_total_devolucao",
                    "ibs_valor_total",
                    "ibs_valor_total_credito_presumido",
                    "ibs_valor_total_condicao_suspensiva",
                    "cbs_valor_total",
                    "cbs_valor_total_diferimento",
                    "cbs_valor_total_devolucao",
                    "cbs_valor_total_credito_presumido",
                    "cbs_valor_total_condicao_suspensiva",
                    "ibs_cbs_is_valor_total",
                    "considerar_ipi_em_ibs_cbs",
                ),
            ),
        ),
        gap_note=(
            "Na rota /cvk/contabil/tabela2/ do TXT constam classificacao_tributaria e alíquotas IBS/CBS, "
            "mas não há campo próprio de CST IBS/CBS, % de diferimento/redução ou compra governamental."
        ),
    ),
    _TopicRule(
        id="nfe_imposto_seletivo",
        models=frozenset({"NF-E", "NF-E/NFC-E"}),
        patterns=(r"\bimposto/is\b", r"\bcstis\b", r"\bcclasstribis\b", r"\bpisespec\b", r"\bvbcis\b", r"\bvis\b", r"imposto seletivo"),
        targets=(
            _TargetSpec("/cvk/contabil/tabela2/", "Relacionada - IS", ("classificacao_tributaria", "is_aliquota")),
            _TargetSpec("/cvk/contabil/nfe/", "Tabela Principal", ("is_valor_total", "ibs_cbs_is_valor_total")),
        ),
        gap_note="O TXT não possui campo de CST do IS nem unidade/quantidade tributável específica do IS em /cvk/contabil/tabela2/.",
    ),
    _TopicRule(
        id="nfe_combustiveis_monofasico",
        models=frozenset({"NF-E", "NF-E/NFC-E"}),
        patterns=(r"\bcombust", r"\banp\b", r"\bmonofas", r"\bgrupo comb\b", r"\bad rem\b", r"\bpbio\b", r"\bmistura etanol\b"),
        targets=(
            _TargetSpec(
                "/cvk/contabil/tabela2/",
                "Relacionada - Informações de Combustível",
                (
                    "combustivel_codigo_anp",
                    "combustivel_descricao_anp",
                    "combustivel_sigla_uf",
                    "icms_aliquota_retido",
                    "icms_base_calculo_mono_retido",
                    "icms_valor_mono_retido",
                ),
            ),
            _TargetSpec(
                "/cvk/contabil/nfe/",
                "Tabela Principal",
                (
                    "ibs_valor_total_monofasico",
                    "cbs_valor_total_monofasico",
                    "ibs_valor_total_monofasico_retencao",
                    "cbs_valor_total_monofasico_retencao",
                    "ibs_valor_total_monofasico_retido",
                    "cbs_valor_total_monofasico_retido",
                ),
            ),
        ),
    ),
    _TopicRule(
        id="nfe_icms_st_difal_benef",
        models=frozenset({"NF-E", "NF-E/NFC-E"}),
        patterns=(
            r"\bicms\b", r"\bdifal\b", r"\bfcp\b", r"\bcsosn\b", r"\bcst\b",
            r"\bcbenef\b", r"\bdesoner", r"\bcest\b", r"\bsuframa\b", r"\bicmsst\b",
        ),
        targets=(
            _TargetSpec(
                "/cvk/contabil/tabela2/",
                "Relacionada - ICMS",
                (
                    "st", "uf_destino", "codigo_cest", "aliquota", "reducao",
                    "origem", "modalidade_bc", "icms_uf_st",
                    "icms_motivo_desoneracao", "icms_deducao_desoneracao", "zerar_valores_bc",
                ),
            ),
            _TargetSpec(
                "/cvk/contabil/tabela2/",
                "Relacionada - ICMS Interestadual",
                ("origem", "destino", "reducao", "aliquota_interestadual", "aliquota_interna", "tipo_calculo_difal"),
            ),
            _TargetSpec(
                "/cvk/contabil/tabela2/",
                "Relacionada - ICMS ST",
                ("st", "aliquota", "reducao", "modalidade_bc"),
            ),
            _TargetSpec(
                "/cvk/contabil/tabela2/",
                "Relacionada - Código de Benefício Fiscal",
                ("st", "uf", "cbnef"),
            ),
            _TargetSpec(
                "/cvk/contabil/nfe/",
                "Tabela Principal",
                (
                    "icms_base_calculo", "icms_valor_total", "icms_base_calculo_st",
                    "icms_valor_total_st", "icms_valor_total_desonerado",
                    "icms_valor_total_fcp", "icms_valor_total_uf_destino",
                    "icms_valor_total_uf_remetente", "incluir_icms_valor_total",
                    "incluir_icms_valor_total_st",
                ),
            ),
        ),
    ),
    _TopicRule(
        id="nfe_pis_cofins_ipi",
        models=frozenset({"NF-E", "NF-E/NFC-E"}),
        patterns=(r"\bpis\b", r"\bcofins\b", r"\bipi\b", r"\bcenq\b", r"\bissqn\b"),
        targets=(
            _TargetSpec("/cvk/contabil/tabela2/", "Relacionada - PIS", ("st", "aliquota")),
            _TargetSpec("/cvk/contabil/tabela2/", "Relacionada - COFINS", ("st", "aliquota")),
            _TargetSpec("/cvk/contabil/tabela2/", "Relacionada - IPI", ("st", "aliquota", "codigo_enquadramento_legal", "soma_bc_icms")),
            _TargetSpec(
                "/cvk/contabil/nfe/",
                "Tabela Principal",
                (
                    "valor_ipi", "valor_pis", "valor_cofins",
                    "pis_valor_retido", "cofins_valor_retido",
                    "considerar_icms_em_pis_cofins", "incluir_valor_ipi_total",
                    "incluir_valor_ipi_devolvido", "incluir_valor_pis_total",
                    "incluir_valor_cofins_total",
                ),
            ),
        ),
    ),
    _TopicRule(
        id="nfe_importacao_exterior",
        models=frozenset({"NF-E", "NF-E/NFC-E"}),
        patterns=(r"\bdi/du-e\b", r"\bdi\b", r"\bdu-e\b", r"importacao", r"exportacao", r"aduaneir", r"desembarac", r"\bafrmm\b", r"drawback", r"embarque", r"despacho", r"\bii\b"),
        targets=(
            _TargetSpec(
                "/cvk/contabil/documentoimportacao/",
                "Documento de Importação",
                (
                    "numero", "data_registro", "local_desembaraco_aduaneiro",
                    "uf_desembaraco_aduaneiro", "data_desembaraco_aduaneiro",
                    "via_transporte", "valor_afrmm", "forma_intermedio",
                    "cnpj", "uf_terceiro", "codigo_exportador",
                ),
            ),
            _TargetSpec(
                "/cvk/contabil/documentoimportacao/",
                "Adição - Vinculada ao Documento",
                ("di", "numero", "numero_sequencial_item", "codigo_fabricante_estrangeiro", "valor_desconto", "numero_drawback"),
            ),
            _TargetSpec(
                "/cvk/contabil/nfe/",
                "Tabela Principal",
                ("importacao", "valor_total_ii", "incluir_valor_ii_total", "uf_local_embarque", "local_embarque", "local_despacho"),
            ),
            _TargetSpec("/cvk/contabil/tabela2/", "Tabela Principal", ("ii_base_calculo",)),
        ),
    ),
    _TopicRule(
        id="nfe_retirada_entrega",
        models=frozenset({"NF-E", "NF-E/NFC-E"}),
        patterns=(r"local de retirada", r"local de entrega", r"\bretirada\b", r"\bentrega\b"),
        targets=(
            _TargetSpec(
                "/cvk/contabil/nfe/",
                "Tabela Principal",
                (
                    "cnpj_retirada", "cpf_retirada", "nome_retirada", "logradouro_retirada",
                    "numero_retirada", "complemento_retirada", "bairro_retirada", "municipio_retirada",
                    "cnpj_entrega", "cpf_entrega", "nome_entrega", "logradouro_entrega",
                    "numero_entrega", "complemento_entrega", "bairro_entrega", "municipio_entrega",
                ),
            ),
        ),
        gap_note="No dicionário TXT (/cvk/contabil/nfe/) não há campo específico de IE para local de retirada/entrega.",
    ),
    _TopicRule(
        id="nfe_intermediario",
        models=frozenset({"NF-E", "NF-E/NFC-E"}),
        patterns=(r"intermediar", r"\bindintermed\b", r"\bcnpjint\b"),
        targets=(
            _TargetSpec(
                "/cvk/contabil/nfe/",
                "Tabela Principal",
                ("indicador_intermediario", "id_intermediario", "cnpj_intermediario"),
            ),
        ),
    ),
    _TopicRule(
        id="nfe_produtos_gtin",
        models=frozenset({"NF-E", "NF-E/NFC-E"}),
        patterns=(r"\bcean\b", r"\bceantrib\b", r"\bgtin\b", r"codigos de barras", r"unidade comercial", r"unidade tributavel", r"cadastros > produtos"),
        targets=(
            _TargetSpec("/cvk/contabil/tabela2/", "Tabela Principal", ("cfop", "ncm", "ncm_m2m", "tipo", "natureza_operacao")),
            _TargetSpec("/cvk/contabil/tabela2/", "Relacionada - ICMS", ("codigo_cest", "origem", "st")),
            _TargetSpec("/cvk/contabil/nfe/", "Tabela Principal", ("cfop", "natureza_operacao", "import_produto", "valor_produtos")),
        ),
        gap_note=(
            "O dicionário TXT do CAVOK não inclui a rota de Cadastro de Produtos nem campos de item/GTIN "
            "(cEAN, cEANTrib, uCom, uTrib, qCom, vUnCom)."
        ),
    ),
    _TopicRule(
        id="nfe_cfop_ncm_operacao",
        models=frozenset({"NF-E", "NF-E/NFC-E"}),
        patterns=(r"\bncm\b", r"\bcfop\b", r"natureza de operacao", r"classificacao fiscal"),
        targets=(
            _TargetSpec("/cvk/contabil/tabela2/", "Tabela Principal", ("cfop", "ncm", "ncm_m2m", "tipo", "natureza_operacao")),
            _TargetSpec("/cvk/contabil/nfe/", "Tabela Principal", ("cfop", "natureza_operacao")),
        ),
    ),
    _TopicRule(
        id="nfe_participantes_emit_dest",
        models=frozenset({"NF-E", "NF-E/NFC-E"}),
        patterns=(
            r"\bemit\b", r"\bdest\b", r"\bcnpj\b", r"\bcpf\b", r"\bie\b", r"\biest\b",
            r"\bim\b", r"\bcrt\b", r"participantes", r"destinatario", r"emitente",
            r"regime tributario", r"simples nacional", r"indiedest", r"suframa",
        ),
        targets=(
            _TargetSpec(
                "/cvk/config/sede/",
                "Tabela Principal",
                (
                    "cnpj", "razao_social", "inscricao_estadual_st", "inscricao_municipal",
                    "municipio_ibge", "uf", "regime_tributario", "situacao_simples_nacional",
                    "regime_apuracao_simples_nacional", "cnae_fiscal",
                ),
            ),
            _TargetSpec(
                "/cvk/clientes/cliente/",
                "Tabela Principal",
                (
                    "cnpj", "razao_social", "ie", "im", "ie_st", "ie_tipo",
                    "contribuinte", "tipo_contribuinte", "documento_tipo", "suframa",
                    "intl", "nif", "motivo_ausencia_nif", "regime", "cnae", "municipio", "uf",
                ),
            ),
            _TargetSpec("/cvk/contabil/nfe/", "Tabela Principal", ("sede", "consumidor_final", "presenca_comprador")),
        ),
    ),
    _TopicRule(
        id="nfe_enderecos_localidades",
        models=frozenset({"NF-E", "NF-E/NFC-E"}),
        patterns=(r"enderemit", r"enderdest", r"\bcmun\b", r"\bcep\b", r"\bcpais\b", r"enderecos e localidades", r"uf e municipio"),
        targets=(
            _TargetSpec(
                "/cvk/clientes/cliente/",
                "Tabela Principal",
                ("municipio", "uf", "cep", "endereco", "numero", "complemento", "bairro", "cidade", "pais", "pais_ibge"),
            ),
            _TargetSpec(
                "/cvk/config/sede/",
                "Tabela Principal",
                ("municipio_ibge", "uf", "cep", "endereco", "numero", "complemento", "bairro", "cidade", "pais"),
            ),
        ),
    ),
    _TopicRule(
        id="nfe_identificacao_referencias",
        models=frozenset({"NF-E", "NF-E/NFC-E"}),
        patterns=(
            r"\bide\b", r"\bdhemi\b", r"\bfinnfe\b", r"\bnfref\b", r"\btpemis\b",
            r"\bchnfe\b", r"\bnnf\b", r"identificacao", r"referenciad", r"duplicidade",
            r"numeracao", r"cancelamento", r"carta de correcao", r"eventos",
        ),
        targets=(
            _TargetSpec(
                "/cvk/contabil/nfe/",
                "Tabela Principal",
                (
                    "serie", "numero", "chave", "status", "status_sefaz", "mensagem_sefaz",
                    "data_autorizacao", "tipo_documento", "local_destino", "data_emissao",
                    "data_entrada_saida", "finalidade_emissao", "consumidor_final",
                    "presenca_comprador", "tipo_nota_debito", "tipo_nota_credito",
                    "nfe_original", "correcao", "justificativa",
                ),
            ),
            _TargetSpec(
                "/cvk/contabil/tabela2/",
                "Tabela Principal",
                ("finalidade_emissao", "consumidor_final", "tipo_nota_debito", "tipo_nota_credito"),
            ),
        ),
    ),
    _TopicRule(
        id="nfe_transporte_frete",
        models=frozenset({"NF-E", "NF-E/NFC-E"}),
        patterns=(r"\btransp\b", r"\bmodfrete\b", r"transportador", r"veiculo", r"placa", r"rntc", r"reboque", r"vagao", r"balsa", r"frete"),
        targets=(
            _TargetSpec(
                "/cvk/contabil/nfe/",
                "Tabela Principal",
                (
                    "modalidade_frete", "transportador", "veiculo_placa", "veiculo_uf",
                    "veiculo_rntc", "veiculo_identificacao_vagao", "veiculo_identificacao_balsa",
                    "transporte_icms_servico", "transporte_icms_base_calculo",
                    "transporte_icms_aliquota", "transporte_icms_valor",
                    "transporte_icms_cfop", "transporte_icms_codigo_municipio", "valor_frete",
                ),
            ),
            _TargetSpec("/cvk/contabil/pedido/", "Tabela Principal", ("transportador", "tipo_frete", "valor_frete")),
        ),
    ),
    _TopicRule(
        id="nfe_cobranca_pagamento",
        models=frozenset({"NF-E", "NF-E/NFC-E"}),
        patterns=(r"\bdetpag\b", r"\btpag\b", r"\bvpag\b", r"\bcobr\b", r"\bfat\b", r"duplicata", r"cobranca", r"pagamento"),
        targets=(
            _TargetSpec(
                "/cvk/contabil/nfe/",
                "Tabela Principal",
                (
                    "forma_pagamento", "forma_pagamento_titulo", "numero_fatura",
                    "valor_original_fatura", "valor_desconto_fatura", "valor_liquido_fatura",
                    "titulo_gerado",
                ),
            ),
            _TargetSpec(
                "/cvk/contabil/pedido/",
                "Tabela Principal",
                ("forma_pagamento", "opcao_pagamento", "data_p1", "data_p2", "data_p3", "valor_p1", "valor_p2", "valor_p3"),
            ),
        ),
    ),
    _TopicRule(
        id="nfe_totais_valores",
        models=frozenset({"NF-E", "NF-E/NFC-E"}),
        patterns=(r"\bicmstot\b", r"\bvprod\b", r"\bvnf\b", r"totais", r"totalizacao", r"arredondamento"),
        targets=(
            _TargetSpec(
                "/cvk/contabil/nfe/",
                "Tabela Principal",
                (
                    "valor_produtos", "valor_frete", "valor_seguro", "valor_outras",
                    "valor_desconto", "valor_total", "enviar_totais_da_nota", "zerar_bc_itens",
                    "incluir_valor_produtos_total", "incluir_icms_valor_total",
                    "incluir_icms_valor_total_st", "incluir_valor_frete_total",
                    "incluir_valor_seguro_total", "incluir_valor_outras_total",
                    "incluir_valor_desconto_total", "incluir_valor_ipi_total",
                ),
            ),
        ),
    ),
    _TopicRule(
        id="nfe_certificado_focus_tecnico",
        models=frozenset({"NF-E", "NF-E/NFC-E"}),
        patterns=(
            r"certificado", r"assinatura", r"schema", r"\bxsd\b", r"namespace", r"leiaute",
            r"disponibilidade", r"status servico", r"servico paralisado", r"servidor de processamento",
            r"consumo indevido", r"icp-brasil", r"\blcr\b", r"\btls\b", r"lote e cabecalho",
        ),
        targets=(
            _TargetSpec(
                "/cvk/config/sede/",
                "Tabela Principal",
                ("certificado", "chave_privada_criptografada", "id_focusnfe", "token_focusnfe_prod", "token_focusnfe_dev", "responsavel_tecnico"),
            ),
            _TargetSpec(
                "/cvk/contabil/nfe/",
                "Tabela Principal",
                ("status", "status_sefaz", "mensagem_sefaz", "url_xml"),
            ),
        ),
        gap_note="Validações de schema XSD, assinatura XML e comunicação SEFAZ ocorrem na camada de integração FocusNFe fora dos formulários do TXT.",
        technical_only=True,
    ),
    # --- CT-e OS ---
    _TopicRule(
        id="cteos_evento_credito_presumido",
        models=frozenset({"CT-E OS"}),
        patterns=(r"credito presumido", r"\bccredpres\b", r"\bgcredpres\b", r"\bxdecpag\b"),
        targets=(
            _TargetSpec(
                "/cvk/contabil/cteos/",
                "Tabela Principal",
                ("chave", "status", "status_sefaz", "mensagem_sefaz", "ibs_valor_estornado", "cbs_valor_estornado"),
            ),
        ),
        gap_note="Campos específicos do evento de crédito presumido (cCredPres, vCredPres, xDecPag) não constam em /cvk/contabil/cteos/ no TXT.",
    ),
    _TopicRule(
        id="cteos_ibscbs_reforma",
        models=frozenset({"CT-E OS"}),
        patterns=(
            r"\bibs\b", r"\bcbs\b", r"\bibscbs\b", r"\bcclasstrib\b", r"\bgtribsn\b",
            r"\bgtribregular\b", r"\bgcompragov\b", r"\bgestornocred\b", r"doacao",
            r"suframa", r"devolucao", r"antecipacao", r"total do df-e",
        ),
        targets=(
            _TargetSpec(
                "/cvk/contabil/cteos/",
                "Tabela Principal",
                (
                    "tipo_compra_governamental", "perc_reducao_aliquota_compra_governamental",
                    "ibs_cbs_situacao_tributaria", "ibs_cbs_classificacao_tributaria",
                    "ibs_cbs_base_calculo", "ibs_uf_aliquota", "ibs_uf_percentual_diferimento",
                    "ibs_uf_valor_diferido", "ibs_uf_valor_tributo_devolvido",
                    "ibs_uf_percentual_reducao_aliquota", "ibs_uf_aliquota_efetiva", "ibs_uf_valor",
                    "ibs_mun_aliquota", "ibs_mun_percentual_diferimento", "ibs_mun_valor_diferido",
                    "ibs_mun_valor_tributo_devolvido", "ibs_mun_percentual_reducao_aliquota",
                    "ibs_mun_aliquota_efetiva", "ibs_mun_valor", "ibs_valor_total",
                    "cbs_aliquota", "cbs_percentual_diferimento", "cbs_valor_diferido",
                    "cbs_valor_tributo_devolvido", "cbs_percentual_reducao_aliquota",
                    "cbs_aliquota_efetiva", "cbs_valor",
                    "ibs_cbs_situacao_tributaria_regular", "ibs_cbs_classificacao_tributaria_regular",
                    "ibs_valor_estornado", "cbs_valor_estornado", "valor_total_dfe",
                ),
            ),
            _TargetSpec(
                "/cvk/stock/servico/",
                "Tabela Principal",
                ("cte_os", "ibs_cbs_situacao_tributaria", "ibs_cbs_classificacao_tributaria", "ibs_uf_aliquota", "ibs_mun_aliquota", "cbs_aliquota"),
            ),
        ),
    ),
    _TopicRule(
        id="cteos_substituicao_complementar",
        models=frozenset({"CT-E OS"}),
        patterns=(r"substituic", r"complementar", r"anulac", r"infctesub", r"infctecomp", r"refctecanc", r"alteracao_tomador"),
        targets=(
            _TargetSpec(
                "/cvk/contabil/cteos/",
                "Tabela Principal",
                (
                    "tipo_documento", "chave_cte_original", "chave_cte_anulacao",
                    "chave_nfe_tomador", "chave_cte_sub", "chave_cte_cancelado",
                    "chave_cte_complementado", "chave_cte_original_anulado",
                    "modelo_documento_sub", "serie_documento_sub", "subserie_documento_sub",
                    "numero_documento_sub", "valor_documento_sub", "data_emissao_documento_sub",
                    "cnpj_emissor_sub", "cpf_emissor_sub", "data_declaracao_anulacao",
                    "indicador_cte_alteracao_tomador",
                ),
            ),
        ),
    ),
    _TopicRule(
        id="cteos_emitente_tomador_autorizados",
        models=frozenset({"CT-E OS"}),
        patterns=(r"emit/", r"toma", r"autxml", r"autorizados", r"cadastro do emitente", r"cadastro do tomador", r"sede emitente"),
        targets=(
            _TargetSpec(
                "/cvk/config/sede/",
                "Tabela Principal",
                ("cnpj", "razao_social", "inscricao_estadual_st", "municipio_ibge", "uf", "regime_tributario", "pessoas_autorizadas_cte_os"),
            ),
            _TargetSpec(
                "/cvk/clientes/cliente/",
                "Tabela Principal",
                ("cnpj", "razao_social", "ie", "ie_tipo", "contribuinte", "municipio", "uf", "cteos_cfop_estadual", "cteos_cfop_interestadual"),
            ),
            _TargetSpec("/cvk/contabil/cteos/", "Tabela Principal", ("sede", "pessoas_autorizadas")),
        ),
    ),
    _TopicRule(
        id="cteos_icms_cfop_valores",
        models=frozenset({"CT-E OS"}),
        patterns=(r"\bicms\b", r"\bcfop\b", r"\binss\b", r"retenc", r"valores, icms"),
        targets=(
            _TargetSpec(
                "/cvk/contabil/cteos/",
                "Tabela Principal",
                (
                    "cfop", "natureza_operacao", "icms_situacao_tributaria",
                    "icms_base_calculo", "icms_aliquota", "icms_valor",
                    "icms_base_calculo_uf_fim", "icms_percentual_fcp_uf_fim",
                    "icms_aliquota_interna_uf_fim", "icms_aliquota_interestadual_uf_fim",
                    "icms_percentual_partilha_uf_fim", "icms_valor_total_fcp_uf_fim",
                    "icms_percentual_partilha_uf_inicio",
                    "valor_total", "valor_receber", "valor_total_tributos",
                    "valor_pis", "valor_cofins", "valor_ir", "valor_inss", "valor_csll",
                ),
            ),
            _TargetSpec("/cvk/clientes/cliente/", "Tabela Principal", ("cteos_cfop_estadual", "cteos_cfop_interestadual")),
        ),
    ),
    _TopicRule(
        id="cteos_certificado_xml_qrcode_resptec",
        models=frozenset({"CT-E OS"}),
        patterns=(r"certificado", r"assinatura", r"qr code", r"qrcode", r"responsavel tecnico", r"validacao xml", r"uso indevido", r"disponibilidade"),
        targets=(
            _TargetSpec(
                "/cvk/config/sede/",
                "Tabela Principal",
                ("certificado", "chave_privada_criptografada", "id_focusnfe", "token_focusnfe_prod", "token_focusnfe_dev", "responsavel_tecnico"),
            ),
            _TargetSpec("/cvk/contabil/cteos/", "Tabela Principal", ("chave", "status", "status_sefaz", "mensagem_sefaz", "url_xml")),
        ),
        gap_note="Geração de QR Code, assinatura XML e envio ao web service SEFAZ ocorrem na integração FocusNFe fora dos campos editáveis do TXT.",
        technical_only=True,
    ),
    _TopicRule(
        id="cteos_prestacao_servico_municipios",
        models=frozenset({"CT-E OS"}),
        patterns=(r"prestacao", r"municipio", r"percurso", r"modal", r"gtv-e", r"multa", r"juros", r"pagamento antecipado", r"meios de pagamento", r"data da emissao", r"identificacao"),
        targets=(
            _TargetSpec(
                "/cvk/contabil/cteos/",
                "Tabela Principal",
                (
                    "numero", "serie", "modelo", "chave", "status", "status_sefaz", "mensagem_sefaz",
                    "servico", "utilizar_parametrizacao_cadastro", "data_emissao", "cfop",
                    "natureza_operacao", "tipo_documento", "tipo_servico",
                    "municipio_envio", "municipio_inicio", "municipio_fim",
                    "percursos_veiculo", "descricao_servico", "quantidade",
                    "valor_total", "valor_receber", "forma_pagamento", "voos",
                ),
            ),
            _TargetSpec("/cvk/stock/servico/", "Tabela Principal", ("nome", "cte_os", "informacoes_adicionais_fisco")),
        ),
    ),
    # --- NFS-e / DPS ---
    _TopicRule(
        id="nfse_certificado_transmissao",
        models=frozenset({"NFS-E/DPS"}),
        patterns=(r"certificado", r"base 64", r"base64", r"descompactad", r"schema", r"assinatura"),
        targets=(
            _TargetSpec("/cvk/config/sede/", "Tabela Principal", ("certificado", "chave_privada_criptografada", "id_focusnfe", "token_focusnfe_prod", "token_focusnfe_dev")),
            _TargetSpec("/cvk/contabil/nfsenacional/", "Tabela Principal", ("status", "mensagem_sefaz", "url_xml")),
        ),
        gap_note="Validação de certificado transmissor/assinatura/compactação gzip-base64 ocorre na camada de transmissão XML.",
        technical_only=True,
    ),
    _TopicRule(
        id="nfse_obra_evento_imovel_veiculo",
        models=frozenset({"NFS-E/DPS"}),
        patterns=(r"\bobra\b", r"\batvevento\b", r"\bevento\b", r"\bimovel\b", r"\bcib\b", r"rodovia", r"pedagio", r"veiculo", r"placa"),
        targets=(
            _TargetSpec(
                "/cvk/contabil/nfsenacional/",
                "Tabela Principal",
                (
                    "codigo_obra", "cep_obra", "logradouro_obra", "numero_obra", "bairro_obra",
                    "codigo_evento", "nome_evento", "data_inicio_evento", "data_fim_evento",
                    "codigo_imovel", "inscricao_imobiliaria_fiscal", "inscricao_imobiliaria_fiscal_imovel",
                    "categoria_veiculo", "numero_eixos_veiculo", "placa_veiculo", "codigo_veiculo",
                ),
            ),
        ),
    ),
    _TopicRule(
        id="nfse_comex_exportacao",
        models=frozenset({"NFS-E/DPS"}),
        patterns=(r"comext", r"exporta", r"importa", r"mdic", r"\bmoeda\b", r"exterior", r"pais_prestacao", r"cpais"),
        targets=(
            _TargetSpec(
                "/cvk/contabil/nfsenacional/",
                "Tabela Principal",
                (
                    "pais_prestacao", "pais_exportacao", "modo_prestacao", "vinculo_negocio",
                    "moeda", "valor_servico_ext", "mecanismo_comercio_ext_prestador",
                    "mecanismo_comercio_ext_tomador", "movimentacao_temporaria_bens",
                    "numero_declaracao_importacao", "numero_registro_exportacao", "mdic",
                ),
            ),
            _TargetSpec("/cvk/config/sede/", "Tabela Principal", ("enviar_pais_nfs",)),
        ),
    ),
    _TopicRule(
        id="nfse_ibscbs_reforma",
        models=frozenset({"NFS-E/DPS"}),
        patterns=(r"\bibs\b", r"\bcbs\b", r"\bibscbs\b", r"\bcclasstrib\b", r"\bcindop\b", r"compragov", r"localidadeincid"),
        targets=(
            _TargetSpec(
                "/cvk/contabil/nfsenacional/",
                "Tabela Principal",
                (
                    "indicador_finalidade_emissao", "consumidor_final", "codigo_indicador_operacao",
                    "tipo_operacao_governamental", "tipo_ente_governamental", "indicador_destinatario",
                    "ibs_cbs_situacao_tributaria", "ibs_cbs_classificacao_tributaria",
                    "ibs_cbs_credito_codigo_classificacao", "ibs_cbs_situacao_tributaria_regular",
                    "ibs_cbs_classificacao_tributaria_regular", "ibs_uf_percentual_diferimento",
                    "ibs_mun_percentual_diferimento", "cbs_percentual_diferimento",
                ),
            ),
            _TargetSpec(
                "/cvk/contabil/nfs/",
                "Tabela Principal",
                (
                    "ibs_cbs_codigo_municipio_incidencia", "ibs_cbs_situacao_tributaria",
                    "ibs_cbs_classificacao_tributaria", "ibs_cbs_base_calculo",
                    "ibs_uf_aliquota", "ibs_mun_aliquota", "cbs_aliquota",
                    "ibs_uf_valor", "ibs_mun_valor", "cbs_valor",
                ),
            ),
            _TargetSpec(
                "/cvk/stock/servico/",
                "Tabela Principal",
                (
                    "codigo_indicador_operacao", "ibs_cbs_situacao_tributaria",
                    "ibs_cbs_classificacao_tributaria", "ibs_uf_aliquota",
                    "ibs_mun_aliquota", "cbs_aliquota",
                ),
            ),
        ),
    ),
    _TopicRule(
        id="nfse_substituicao_cancelamento",
        models=frozenset({"NFS-E/DPS"}),
        patterns=(r"substitu", r"\bchsubst", r"motivo", r"rps", r"cancel"),
        targets=(
            _TargetSpec(
                "/cvk/contabil/nfsenacional/",
                "Tabela Principal",
                ("chave_nfse", "codigo_justificativa_substituicao", "motivo_substituicao", "justificativa"),
            ),
            _TargetSpec(
                "/cvk/contabil/nfs/",
                "Tabela Principal",
                ("numero_rps_substituido", "serie_rps_substituido", "tipo_rps_substituido", "justificativa"),
            ),
        ),
    ),
    _TopicRule(
        id="nfse_participantes_prest_toma_interm",
        models=frozenset({"NFS-E/DPS"}),
        patterns=(r"emit", r"prest", r"\btoma\b", r"interm", r"\bcnpj\b", r"\bcpf\b", r"simples nacional", r"opSimpNac", r"regEspTrib", r"\bnif\b", r"\bcaepf\b"),
        targets=(
            _TargetSpec(
                "/cvk/config/sede/",
                "Tabela Principal",
                (
                    "cnpj", "razao_social", "inscricao_municipal", "municipio_ibge", "uf",
                    "situacao_simples_nacional", "regime_apuracao_simples_nacional",
                    "tipos_regimes_especiais_tributacao_municipal", "regime_especial_issqn",
                    "enviar_campos_nfs_nacional", "campos_nfse_nao_enviar", "enviar_destinatario_quando_tomador",
                ),
            ),
            _TargetSpec(
                "/cvk/clientes/cliente/",
                "Tabela Principal",
                ("cnpj", "razao_social", "im", "municipio", "uf", "nif", "motivo_ausencia_nif", "caepf", "intl"),
            ),
            _TargetSpec("/cvk/contabil/nfsenacional/", "Tabela Principal", ("sede", "cliente", "emitente_dps", "municipio_emissor")),
        ),
    ),
    _TopicRule(
        id="nfse_servico_iss_tributos",
        models=frozenset({"NFS-E/DPS"}),
        patterns=(r"\biss", r"\bnbs\b", r"\bcnae\b", r"aliquota", r"\bpais\b", r"municipio", r"cloc", r"servico", r"\bpis\b", r"\bcofins\b", r"retenc", r"deduc", r"desconto", r"\bdps\b", r"\bvalores\b"),
        targets=(
            _TargetSpec(
                "/cvk/contabil/nfsenacional/",
                "Tabela Principal",
                (
                    "serie_dps", "numero_dps", "data_emissao", "data_competencia",
                    "municipio_emissor", "municipio_prestacao",
                    "codigo_tributacao_nacional_iss", "codigo_tributacao_municipal_iss",
                    "codigo_nbs", "servico", "utilizar_parametrizacao_cadastro",
                    "valor_servico", "desconto_incondicionado", "desconto_condicionado",
                    "percentual_deducao_servico", "valor_deducao_servico", "valor_liquido",
                    "tributacao_iss", "numero_beneficio_municipal",
                    "valor_reducao_base_calculo", "percentual_reducao_base_calculo",
                    "tipo_exigibilidade_suspensa", "numero_processo_suspensao", "tipo_imunidade",
                    "percentual_aliquota_relativa_municipio", "tipo_retencao_iss",
                    "situacao_tributaria_pis_cofins", "base_calculo_pis_cofins",
                    "aliquota_pis", "aliquota_cofins", "valor_pis", "valor_cofins",
                    "tipo_retencao_pis_cofins", "valor_cp", "valor_irrf", "valor_csll",
                ),
            ),
            _TargetSpec(
                "/cvk/contabil/nfs/",
                "Tabela Principal",
                (
                    "servico", "municipio", "municipio_incidencia", "aliquota_iss",
                    "valor_iss", "valor_iss_retido", "iss_retido", "iss_retido_focus",
                    "exigibilidade_suspensa", "valor_bc", "valor_total", "valor_liquido",
                    "codigo_tributacao_nacional_iss",
                ),
            ),
            _TargetSpec(
                "/cvk/stock/servico/",
                "Tabela Principal",
                (
                    "nome", "codigo_nbs", "cnae", "tributacao_iss",
                    "codigo_tributacao_nacional_iss", "codigo_tributacao_municipal_iss",
                    "tipo_exigibilidade_suspensa", "tipo_imunidade", "tipo_retencao_iss",
                    "iss_aliquota", "iss_retido_focus", "nfse", "nfse_nacional",
                ),
            ),
        ),
    ),
)


@lru_cache(maxsize=1)
def _cavok_index() -> tuple[dict[tuple[str, str, str], dict[str, str]], dict[str, dict[str, str]]]:
    catalog = load_cavok_dictionary()
    field_index: dict[tuple[str, str, str], dict[str, str]] = {}
    route_index: dict[str, dict[str, str]] = {}
    for route in catalog["routes"]:
        route_index[route["path"]] = {
            "module": route["module"],
            "menu": route["menu"],
            "route": route["path"],
        }
        for table in route["tables"]:
            for field in table["fields"]:
                field_index[(route["path"], table["name"], field["name"])] = {
                    "module": route["module"],
                    "menu": route["menu"],
                    "route": route["path"],
                    "table": table["name"],
                    "field": field["name"],
                    "label": field["label"],
                }
    return field_index, route_index


def _normalize_model(document_model: str | None) -> str:
    value = _norm(document_model).upper().replace(" ", "")
    aliases = {
        "NFE": "NF-E",
        "NF-E": "NF-E",
        "NFCE": "NFC-E",
        "NFC-E": "NFC-E",
        "NF-E/NFC-E": "NF-E/NFC-E",
        "CTEOS": "CT-E OS",
        "CT-EOS": "CT-E OS",
        "CTE-OS": "CT-E OS",
        "NFSE": "NFS-E/DPS",
        "NFS-E": "NFS-E/DPS",
        "NFS-E/DPS": "NFS-E/DPS",
        "DPS": "NFS-E/DPS",
    }
    return aliases.get(value, value or "NF-E")


def crossref_error_to_cavok(
    *,
    document_model: str | None,
    title: str = "",
    category: str = "",
    business_rule: str = "",
    fields_to_check: str = "",
    system_location: str = "",
    xml_path: str = "",
    xml_field: str = "",
) -> dict[str, Any]:
    """Cross-reference one fiscal error/rule with exact routes, tables and fields from dicionario_dados_cavok.txt."""
    model = _normalize_model(document_model)
    field_index, _route_index = _cavok_index()
    haystack = _norm(
        " | ".join(
            part
            for part in (category, system_location, fields_to_check, xml_path, xml_field, title, business_rule)
            if part
        )
    )

    matched_rules: list[_TopicRule] = []
    specific_haystack = _norm(
        " | ".join(part for part in (fields_to_check, xml_path, xml_field, title) if part)
    )
    for rule in _TOPIC_RULES:
        if rule.models is not None and model not in rule.models:
            continue
        if any(re.search(pattern, specific_haystack) for pattern in rule.patterns):
            matched_rules.append(rule)
            if rule.id == "nfce_sem_rota_txt":
                break

    if not matched_rules:
        for rule in _TOPIC_RULES:
            if rule.models is not None and model not in rule.models:
                continue
            if any(re.search(pattern, haystack) for pattern in rule.patterns):
                matched_rules.append(rule)
                if rule.id == "nfce_sem_rota_txt":
                    break

    if not matched_rules:
        if model in {"NF-E", "NF-E/NFC-E"}:
            matched_rules.append(
                _TopicRule(
                    id="nfe_fallback_documento",
                    models=frozenset({"NF-E", "NF-E/NFC-E"}),
                    patterns=(),
                    targets=(
                        _TargetSpec(
                            "/cvk/contabil/nfe/",
                            "Tabela Principal",
                            ("serie", "numero", "chave", "status", "status_sefaz", "mensagem_sefaz", "cfop", "natureza_operacao"),
                        ),
                    ),
                )
            )
        elif model == "CT-E OS":
            matched_rules.append(next(r for r in _TOPIC_RULES if r.id == "cteos_prestacao_servico_municipios"))
        elif model == "NFS-E/DPS":
            matched_rules.append(next(r for r in _TOPIC_RULES if r.id == "nfse_servico_iss_tributos"))

    grouped: dict[tuple[str, str], dict[str, Any]] = {}
    gap_notes: list[str] = []
    matched_rule_ids: list[str] = []

    for rule in matched_rules[:3]:
        matched_rule_ids.append(rule.id)
        if rule.gap_note and rule.gap_note not in gap_notes:
            gap_notes.append(rule.gap_note)
        for spec in rule.targets:
            key = (spec.route, spec.table)
            bucket = grouped.get(key)
            for field_name in spec.fields:
                resolved = field_index.get((spec.route, spec.table, field_name))
                if resolved is None:
                    continue
                if bucket is None:
                    bucket = {
                        "module": resolved["module"],
                        "menu": resolved["menu"],
                        "route": resolved["route"],
                        "table": resolved["table"],
                        "fields": [],
                    }
                    grouped[key] = bucket
                pair = {"field": resolved["field"], "label": resolved["label"]}
                if pair not in bucket["fields"]:
                    bucket["fields"].append(pair)

    if model == "NF-E/NFC-E":
        nfce_note = "Dicionário TXT não possui rota exclusiva de NFC-e (modelo 65); mapeado via NF-e/Parametrizações/Sede/Cliente."
        if nfce_note not in gap_notes:
            gap_notes.append(nfce_note)

    mappings = list(grouped.values())
    all_technical = bool(matched_rules) and all(rule.technical_only for rule in matched_rules[:3])
    if model == "NFC-E":
        coverage = "sem_rota_no_txt"
    elif mappings and not all_technical and not gap_notes:
        coverage = "mapeado_exato"
    elif mappings:
        coverage = "mapeado_parcial_ou_tecnico"
    else:
        coverage = "sem_cobertura_no_txt"

    routes = list(dict.fromkeys(item["route"] for item in mappings))
    menus = list(dict.fromkeys(item["menu"] for item in mappings))
    tables = list(dict.fromkeys(f"{item['route']} [{item['table']}]" for item in mappings))
    formatted_fields = [
        f"{item['route']} [{item['table']}]: {field['field']} = {field['label']}"
        for item in mappings
        for field in item["fields"]
    ]

    return {
        "coverage": coverage,
        "matched_rule_ids": matched_rule_ids,
        "routes": routes,
        "menus": menus,
        "tables": tables,
        "mappings": mappings,
        "formatted_fields": formatted_fields,
        "gap_notes": gap_notes,
    }


def enrich_error_entry_with_cavok(entry: dict[str, Any]) -> dict[str, Any]:
    """Attach verified CAVOK dictionary cross-references to an imported error entry."""
    model = entry.get("document_model")
    rules = entry.get("rules") or []
    combined_mappings: dict[tuple[str, str], dict[str, Any]] = {}
    gap_notes: list[str] = []
    coverages: list[str] = []

    targets_to_eval = rules if rules else [{}]
    for rule in targets_to_eval:
        crossref = crossref_error_to_cavok(
            document_model=model,
            title=entry.get("title", ""),
            category=rule.get("category", ""),
            business_rule=rule.get("business_rule", "") or entry.get("description", ""),
            fields_to_check=rule.get("fields_to_check", ""),
            system_location=rule.get("system_location", ""),
            xml_path=rule.get("xml_path", ""),
            xml_field=rule.get("xml_field", ""),
        )
        coverages.append(crossref["coverage"])
        for note in crossref["gap_notes"]:
            if note not in gap_notes:
                gap_notes.append(note)
        for item in crossref["mappings"]:
            key = (item["route"], item["table"])
            bucket = combined_mappings.get(key)
            if bucket is None:
                bucket = {
                    "module": item["module"],
                    "menu": item["menu"],
                    "route": item["route"],
                    "table": item["table"],
                    "fields": list(item["fields"]),
                }
                combined_mappings[key] = bucket
            else:
                for field in item["fields"]:
                    if field not in bucket["fields"]:
                        bucket["fields"].append(field)
        if rule:
            rule["cavok_routes"] = "; ".join(crossref["routes"])
            rule["cavok_fields"] = "; ".join(
                f"{field['field']} ({field['label']})"
                for item in crossref["mappings"]
                for field in item["fields"][:8]
            )
            rule["cavok_coverage"] = crossref["coverage"]
            if crossref["gap_notes"]:
                rule["cavok_gaps"] = " | ".join(crossref["gap_notes"])

    mappings_list = list(combined_mappings.values())
    if "mapeado_exato" in coverages:
        overall_coverage = "mapeado_exato"
    elif "mapeado_parcial_ou_tecnico" in coverages:
        overall_coverage = "mapeado_parcial_ou_tecnico"
    else:
        overall_coverage = coverages[0] if coverages else "sem_cobertura_no_txt"

    entry["cavok_crossref"] = {
        "source_dictionary": "docs/dicionarios/dicionario_dados_cavok.txt",
        "coverage": overall_coverage,
        "routes": list(dict.fromkeys(item["route"] for item in mappings_list)),
        "menus": list(dict.fromkeys(item["menu"] for item in mappings_list)),
        "mappings": mappings_list,
        "gap_notes": gap_notes,
    }
    return entry
