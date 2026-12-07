"""Varredor e base de conhecimento de erros e perguntas frequentes (FAQ) de documentos fiscais."""

from __future__ import annotations

import os
import time
import urllib.parse
from typing import Any

import httpx
from lxml import html

import httpx

from app.auth.db import get_conn
from app.data.fiscal_tables import search_cfop, search_ncm, search_nfse_services, search_reforma
from app.scrapers.sefaz_scraper import list_technical_notes
from app.data.fiscal_tables import search_reforma
from app.scrapers.sefaz_scraper import list_technical_notes

SEED_FAQS: list[dict[str, str]] = [
    {
        "code": "Rejeição 204",
        "title": "Duplicidade de NF-e",
        "doc_type": "NF-e / NFC-e",
        "category": "Autorização",
        "description": "Ocorre quando já existe uma NF-e autorizada na SEFAZ com a mesma chave de acesso (mesmo CNPJ emitente, modelo, série e número).",
        "solution": "Verifique se a nota já foi autorizada anteriormente consultando a chave de acesso. Caso contrário, utilize o próximo número sequencial disponível ou recupere o protocolo de autorização.",
        "source_url": "https://www.nfe.fazenda.gov.br/portal/principal.aspx",
    },
    {
        "code": "Rejeição 215",
        "title": "Falha no schema XML",
        "doc_type": "NF-e / NFC-e / NFS-e",
        "category": "Estrutura XML",
        "description": "O XML enviado não está em conformidade com o esquema XSD vigente da SEFAZ (tags faltantes, ordem incorreta, tamanho de campo inválido ou caracteres especiais não escapados).",
        "solution": "Valide o XML contra o XSD oficial da versão 4.00, remova acentos/caracteres inválidos se necessário e verifique campos obrigatórios como NCM (8 dígitos) e CFOP (4 dígitos).",
        "source_url": "https://www.nfe.fazenda.gov.br/portal/principal.aspx",
    },
    {
        "code": "Rejeição 539",
        "title": "Duplicidade de NF-e com diferença na Chave de Acesso",
        "doc_type": "NF-e",
        "category": "Autorização",
        "description": "Já existe uma NF-e autorizada com o mesmo CNPJ, modelo, série e número, mas com código numérico (cNF) ou data de emissão diferente.",
        "solution": "Não reutilize o mesmo número de nota com outro cNF. Consulte a nota original na SEFAZ ou avance para o próximo número.",
        "source_url": "https://www.nfe.fazenda.gov.br/portal/principal.aspx",
    },
    {
        "code": "Rejeição 610",
        "title": "Total da NF-e difere do somatório dos Valores que compõem o valor total da NF-e",
        "doc_type": "NF-e / NFC-e",
        "category": "Cálculo / Totais",
        "description": "O campo vNF (Valor Total da NF-e) não bate com a soma: vProd - vDesc - vICMSDeson + vST + vFCPST + vFrete + vSeg + vOutro + vII + vIPI + vIPIDevol.",
        "solution": "Recalcule os totais dos itens e confira arredondamentos de centavos, descontos (vDesc) e frete/outras despesas acessórias.",
        "source_url": "https://www.nfe.fazenda.gov.br/portal/principal.aspx",
    },
    {
        "code": "Rejeição 938",
        "title": "Não informada vBCSTRet, pST, vICMSSubstituto e vICMSSTRet",
        "doc_type": "NF-e / NFC-e",
        "category": "Tributação / ICMS-ST",
        "description": "Para operações com CST 60 ou CSOSN 500 destinadas a não contribuinte ou em operações específicas, a SEFAZ exige os valores retidos anteriormente por substituição tributária.",
        "solution": "Preencha os campos de ICMS-ST retido anteriormente (vBCSTRet, pST, vICMSSubstituto, vICMSSTRet) com base na nota de compra ou informe zeros conforme regra da UF.",
        "source_url": "https://www.nfe.fazenda.gov.br/portal/principal.aspx",
    },
    {
        "code": "Rejeição 778",
        "title": "Informado NCM inexistente",
        "doc_type": "NF-e / NFC-e",
        "category": "Cadastro / NCM",
        "description": "O código NCM informado no item não existe na tabela oficial vigente da Receita Federal / MDIC.",
        "solution": "Consulte a aba 'Consulta NCM' para verificar o código atualizado de 8 dígitos vigente na tabela TIPI/NCM.",
        "source_url": "https://www.gov.br/receitafederal",
    },
    {
        "code": "Rejeição 528",
        "title": "Valor do ICMS difere do produto BC e Alíquota",
        "doc_type": "NF-e",
        "category": "Cálculo / ICMS",
        "description": "O valor informado em vICMS não corresponde a (vBC * pICMS / 100), respeitando a tolerância de R$ 0,01.",
        "solution": "Verifique se a base de cálculo (vBC) inclui frete/despesas quando aplicável e recalcule vICMS com 2 casas decimais.",
        "source_url": "https://www.nfe.fazenda.gov.br/portal/principal.aspx",
    },
    {
        "code": "FAQ Reforma 01",
        "title": "Como funcionará o destaque de IBS e CBS na NF-e em 2026?",
        "doc_type": "NF-e / NFC-e / NFS-e",
        "category": "Reforma Tributária",
        "description": "Em 2026 inicia-se o período de testes da Reforma Tributária (EC 132/2023 e LC 214/2025) com alíquota-teste de 0,9% para CBS e 0,1% para IBS.",
        "solution": "Conforme a NT 2025.001, os novos grupos de IBS/CBS devem ser preenchidos no XML. O valor destacado em 2026 é compensável com PIS/COFINS ou dispensado de recolhimento se cumpridas as obrigações acessórias.",
        "source_url": "https://www.gov.br/fazenda/pt-br/acesso-a-informacao/acoes-e-programas/reforma-tributaria",
    },
    {
        "code": "FAQ NFS-e 01",
        "title": "Qual a diferença entre RPS e NFS-e?",
        "doc_type": "NFS-e",
        "category": "Conceitos Gerais",
        "description": "O RPS (Recibo Provisório de Serviços) é um documento emitido pelo prestador em caso de indisponibilidade ou lote, que deve ser convertido em NFS-e junto à prefeitura.",
        "solution": "Envie o lote de RPS para o webservice da prefeitura (padrão ABRASF ou Padrão Nacional) dentro do prazo legal do município para gerar a NFS-e definitiva.",
        "source_url": "https://www.gov.br/nfse/pt-br",
    },
    {
        "code": "Rejeição 203",
        "title": "Emissor não habilitado para emissão de NF-e",
        "doc_type": "NF-e / NFC-e",
        "category": "Cadastro / Credenciamento",
        "description": "A empresa emitente não está credenciada na SEFAZ da sua UF para emitir NF-e ou NFC-e no ambiente (produção ou homologação).",
        "solution": "Verifique a regularidade da Inscrição Estadual (IE) e solicite o credenciamento de emissor junto à SEFAZ estadual.",
        "source_url": "https://www.nfe.fazenda.gov.br/portal/principal.aspx",
    },
    {
        "code": "Rejeição 213",
        "title": "CNPJ-Base do Emitente difere do CNPJ-Base do Certificado Digital",
        "doc_type": "NF-e / NFC-e",
        "category": "Certificado Digital",
        "description": "O certificado digital (e-CNPJ) utilizado para assinar o XML pertence a um CNPJ-base diferente do CNPJ do emitente informado na tag <emit>.",
        "solution": "Selecione o certificado digital correto correspondente à empresa emissora (mesmos 8 primeiros dígitos do CNPJ).",
        "source_url": "https://www.nfe.fazenda.gov.br/portal/principal.aspx",
    },
    {
        "code": "Rejeição 207",
        "title": "CNPJ do emitente inválido",
        "doc_type": "NF-e / NFC-e",
        "category": "Cadastro / Emitente",
        "description": "O número do CNPJ do emitente informado no XML possui dígitos verificadores inválidos ou formatação incorreta.",
        "solution": "Corrija o CNPJ do emitente no cadastro da empresa utilizando apenas os 14 dígitos numéricos válidos.",
        "source_url": "https://www.nfe.fazenda.gov.br/portal/principal.aspx",
    },
    {
        "code": "Rejeição 209",
        "title": "IE do emitente inválida",
        "doc_type": "NF-e / NFC-e",
        "category": "Cadastro / Emitente",
        "description": "A Inscrição Estadual (IE) do emitente está incorreta, suspensa ou não confere com o Cadastro Centralizado de Contribuintes (CCC).",
        "solution": "Consulte o Sintegra ou o CCC da UF do emitente e atualize a Inscrição Estadual sem pontuação.",
        "source_url": "https://www.nfe.fazenda.gov.br/portal/principal.aspx",
    },
    {
        "code": "Rejeição 212",
        "title": "Data de emissão NF-e posterior à data de recebimento",
        "doc_type": "NF-e / NFC-e",
        "category": "Datas / Prazos",
        "description": "A data/hora de emissão (dhEmi) informada no XML está adiantada em relação ao relógio oficial dos servidores da SEFAZ.",
        "solution": "Sincronize o relógio e o fuso horário (Horário de Brasília / NTP) do servidor ou computador emissor.",
        "source_url": "https://www.nfe.fazenda.gov.br/portal/principal.aspx",
    },
    {
        "code": "Rejeição 508",
        "title": "CST incompatível na operação com Não Contribuinte",
        "doc_type": "NF-e / NFC-e",
        "category": "Tributação / CST",
        "description": "Foi informado um CST/CSOSN incompatível com operação destinada a consumidor final não contribuinte (indIEDest=9).",
        "solution": "Revise o CST/CSOSN e o CFOP do item (ex: utilizar CST 00, 20, 40, 41, 60 ou CSOSN 102, 103, 300, 400, 500 conforme o regime).",
        "source_url": "https://www.nfe.fazenda.gov.br/portal/principal.aspx",
    },
    {
        "code": "Rejeição 382",
        "title": "CFOP não permitido para o CST informado",
        "doc_type": "NF-e / NFC-e",
        "category": "Tributação / CFOP",
        "description": "O CFOP informado no item não é compatível com o Código de Situação Tributária (CST/CSOSN) utilizado.",
        "solution": "Verifique a tabela de compatibilidade CFOP x CST/CSOSN no Manual de Orientação do Contribuinte (MOC) e ajuste o item.",
        "source_url": "https://www.nfe.fazenda.gov.br/portal/principal.aspx",
    },
    {
        "code": "Rejeição E160",
        "title": "Arquivo em desacordo com o XML Schema (ABRASF)",
        "doc_type": "NFS-e",
        "category": "Estrutura XML",
        "description": "O XML do RPS/NFS-e não atende ao schema XSD exigido pela prefeitura ou pelo Padrão Nacional (tags ausentes, ordem incorreta ou formato inválido).",
        "solution": "Valide os campos obrigatórios (tomador, código de serviço LC 116, CNAE, alíquota) e remova caracteres especiais não escapados.",
        "source_url": "https://www.gov.br/nfse/pt-br",
    },
    {
        "code": "Rejeição E43",
        "title": "Inscrição Municipal do prestador não encontrada",
        "doc_type": "NFS-e",
        "category": "Cadastro / Prestador",
        "description": "A Inscrição Municipal (IM) informada no XML não foi localizada ou não está ativa para emissão de NFS-e na prefeitura.",
        "solution": "Confira a Inscrição Municipal no cadastro da empresa (apenas números) e verifique se o CNPJ está habilitado no webservice municipal.",
        "source_url": "https://www.gov.br/nfse/pt-br",
    },
    {
        "code": "Rejeição E178",
        "title": "Inconsistência de regra de negócio ou tributação do RPS",
        "doc_type": "NFS-e",
        "category": "Tributação / ISS",
        "description": "Erro na validação de regras de negócio do RPS no padrão ABRASF, geralmente ligado à Natureza da Operação, alíquota de ISS ou retenções incompatíveis.",
        "solution": "Revise a Natureza da Operação, a alíquota do ISS para o CNAE/serviço e as retenções (PIS/COFINS/CSLL/IRRF) conforme o manual da prefeitura.",
        "source_url": "https://www.gov.br/nfse/pt-br",
    },
    {
        "code": "MOC - Fluxo de Emissão",
        "title": "Lógica de Emissão e Autorização de NF-e / NFC-e (MOC 7.0)",
        "doc_type": "NF-e / NFC-e",
        "category": "MOC / Emissão",
        "description": "Pelo Manual de Orientação do Contribuinte (MOC), a emissão segue 6 etapas: (1) Montagem do XML no leiaute 4.00; (2) Geração da Chave de Acesso de 44 dígitos; (3) Assinatura Digital XMLDSig com e-CNPJ; (4) Validação contra o Schema XSD; (5) Transmissão síncrona/assíncrona ao WebService NFeAutorizacao4; (6) Retorno cStat=100 (Autorizado) com protocolo nProt.",
        "solution": "Garanta que o XML passe na validação XSD antes da transmissão, que o certificado esteja válido e que o relógio esteja sincronizado com o Horário de Brasília.",
        "source_url": "https://www.nfe.fazenda.gov.br/portal/listaConteudo.aspx?tipoConteudo=04BIflQt1aY=",
    },
    {
        "code": "MOC - Chave de Acesso",
        "title": "Formação da Chave de Acesso (44 dígitos) e Módulo 11",
        "doc_type": "NF-e / NFC-e",
        "category": "MOC / Emissão",
        "description": "A Chave de Acesso (44 dígitos) é composta por: cUF (2) + AAMM (4) + CNPJ (14) + mod (2: 55 NF-e / 65 NFC-e) + serie (3) + nNF (9) + tpEmis (1) + cNF (8) + cDV (1). O cDV é calculado pelo algoritmo Módulo 11 com pesos de 2 a 9 da direita para a esquerda.",
        "solution": "Em caso de Rejeição de Chave de Acesso ou cDV inválido, verifique se o CNPJ, modelo, série e número têm zeros à esquerda corretos e recalcule o dígito verificador em Módulo 11.",
        "source_url": "https://www.nfe.fazenda.gov.br/portal/listaConteudo.aspx?tipoConteudo=04BIflQt1aY=",
    },
    {
        "code": "MOC - Contingência",
        "title": "Modos de Contingência na Emissão (tpEmis)",
        "doc_type": "NF-e / NFC-e",
        "category": "MOC / Emissão",
        "description": "Quando a SEFAZ autorizadora está indisponível, o MOC define os modos de contingência via tag tpEmis: 1=Normal; 4=EPEC (Evento Prévio); 6=SVC-AN; 7=SVC-RS (NF-e); 9=Contingência Offline (exclusiva para NFC-e, com prazo de transmissão de até 24h).",
        "solution": "Para NF-e utilize SVC-AN ou SVC-RS conforme a UF; para NFC-e utilize tpEmis=9 (Offline) e transmita o XML assim que a conexão retornar.",
        "source_url": "https://www.nfe.fazenda.gov.br/portal/listaConteudo.aspx?tipoConteudo=04BIflQt1aY=",
    },
    {
        "code": "MOC - Eventos Pós-Emissão",
        "title": "Cancelamento, Carta de Correção (CC-e) e Inutilização",
        "doc_type": "NF-e / NFC-e",
        "category": "MOC / Emissão",
        "description": "Após autorizada (cStat=100), a NF-e pode ser cancelada (tpEvento=110111, prazo padrão de 24h) se não houver circulação. Pequenos erros sem impacto fiscal usam CC-e (tpEvento=110110). Numerações puladas devem ser inutilizadas via NFeInutilizacao4 até o 10º dia do mês seguinte.",
        "solution": "Nunca reutilize número de nota rejeitada por duplicidade ou pulada; utilize o serviço de Inutilização para manter a sequência fiscal regular.",
        "source_url": "https://www.nfe.fazenda.gov.br/portal/listaConteudo.aspx?tipoConteudo=04BIflQt1aY=",
    },
    {
        "code": "MOC - IBS/CBS (NT 2025.002)",
        "title": "Lógica de Preenchimento IBS/CBS na Emissão (cIndOp, CST e cClassTrib)",
        "doc_type": "NF-e / NFC-e / NFS-e",
        "category": "MOC / Emissão",
        "description": "Na Reforma Tributária (LC 214/2025 e NT 2025.002), cada item exige o grupo IBSCBS com CST (3 dígitos), cClassTrib (6 dígitos, onde os 3 primeiros coincidem com o CST) e, nas operações aplicáveis, cIndOp (6 dígitos) para definir o local da operação pelo princípio do destino (Art. 11).",
        "solution": "Consulte a aba 'cIndOp × cClassTrib' para cruzar o tipo de operação, o local do consumo e o enquadramento legal antes de transmitir o XML.",
        "source_url": "https://www.nfe.fazenda.gov.br/portal/listaConteudo.aspx?tipoConteudo=04BIflQt1aY=",
    },
    {
        "code": "CST 00 - ICMS",
        "title": "Tributada integralmente (ICMS)",
        "doc_type": "NF-e / NFC-e",
        "category": "Tributação / ICMS",
        "description": "CST 00 do ICMS indica operação tributada integralmente, sem redução de base de cálculo, isenção ou substituição tributária.",
        "solution": "Informe vBC, pICMS e vICMS normalmente no grupo <ICMS00>.",
        "source_url": "https://www.confaz.fazenda.gov.br/",
    },
    {
        "code": "CST 10 - ICMS",
        "title": "Tributada e com cobrança do ICMS por substituição tributária",
        "doc_type": "NF-e / NFC-e",
        "category": "Tributação / ICMS-ST",
        "description": "CST 10 do ICMS aplica-se ao contribuinte substituto que destaca o ICMS próprio e também retém o ICMS-ST.",
        "solution": "Preencha <ICMS10> com os campos do ICMS próprio (vBC, pICMS, vICMS) e do ICMS-ST (vBCST, pICMSST, vICMSST).",
        "source_url": "https://www.confaz.fazenda.gov.br/",
    },
    {
        "code": "CST 20 - ICMS",
        "title": "Com redução de base de cálculo (ICMS)",
        "doc_type": "NF-e / NFC-e",
        "category": "Tributação / ICMS",
        "description": "CST 20 do ICMS é utilizado quando a operação possui benefício fiscal de redução na base de cálculo do ICMS (ex: cesta básica estadual, máquinas/equipamentos conforme convênio).",
        "solution": "No grupo <ICMS20>, informe pRedBC (percentual de redução), vBC já reduzida, pICMS e vICMS. Se houver desoneração exigida pela UF, informe vICMSDeson e motDesICMS.",
        "source_url": "https://www.confaz.fazenda.gov.br/",
    },
    {
        "code": "CST 40 / 41 / 50 - ICMS",
        "title": "Isenta (40), Não tributada (41) ou Suspensão (50) do ICMS",
        "doc_type": "NF-e / NFC-e",
        "category": "Tributação / ICMS",
        "description": "CST 40 (Isenta), 41 (Não tributada) e 50 (Suspensão) dispensam o destaque de ICMS próprio na operação.",
        "solution": "Utilize o grupo <ICMS40> e informe vICMSDeson/motDesICMS quando exigido pela legislação da UF.",
        "source_url": "https://www.confaz.fazenda.gov.br/",
    },
    {
        "code": "CST 60 - ICMS",
        "title": "ICMS cobrado anteriormente por substituição tributária",
        "doc_type": "NF-e / NFC-e",
        "category": "Tributação / ICMS-ST",
        "description": "CST 60 do ICMS é usado pelo contribuinte substituído na revenda de mercadoria cujo ICMS-ST já foi retido na etapa anterior.",
        "solution": "No grupo <ICMS60>, informe vBCSTRet, pST, vICMSSubstituto e vICMSSTRet conforme a nota de entrada (atenção à Rejeição 938).",
        "source_url": "https://www.confaz.fazenda.gov.br/",
    },
    {
        "code": "Cálculo DIFAL (EC 87/2015)",
        "title": "Cálculo do DIFAL para Consumidor Final Não Contribuinte",
        "doc_type": "NF-e",
        "category": "Cálculo / Tributação",
        "description": "Nas operações interestaduais destinadas a consumidor final não contribuinte (indIEDest=9, CFOP 6108), incide o Diferencial de Alíquotas (DIFAL) previsto na EC 87/2015 e LC 190/2022.",
        "solution": "Calcule a diferença entre a alíquota interna da UF de destino e a alíquota interestadual (4%, 7% ou 12%) e preencha o grupo <ICMSUFDest> (vBCUFDest, pICMSUFDest, pICMSInter, vICMSUFDest).",
        "source_url": "https://www.planalto.gov.br/ccivil_03/leis/lcp/lcp190.htm",
    },
    {
        "code": "NFS-e - Retenções (LC 116 / Lei 10.833)",
        "title": "Regras de Retenção de ISS, PIS, COFINS, CSLL e IRRF na NFS-e",
        "doc_type": "NFS-e",
        "category": "Cálculo / Retenções",
        "description": "Na NFS-e, o ISS pode ser retido pelo tomador nos casos previstos no Art. 6º da LC 116/2003. Já PIS (0,65%), COFINS (3,0%), CSLL (1,0%) — CSRF 4,65% (Lei 10.833/2003, Art. 30) — e IRRF (1,0% ou 1,5%) aplicam-se a serviços profissionais entre pessoas jurídicas não optantes pelo Simples Nacional.",
        "solution": "Verifique o enquadramento do prestador (Simples Nacional é dispensado de retenção de CSRF/IRRF) e preencha issRetido, vRetPIS, vRetCOFINS, vRetCSLL e vRetIRRF.",
        "source_url": "https://www.planalto.gov.br/ccivil_03/leis/lcp/lcp116.htm",
    },
    {
        "code": "NFS-e - Local de Incidência (Art. 3º LC 116)",
        "title": "Onde o ISS é devido: Município do Prestador vs. Local da Prestação",
        "doc_type": "NFS-e",
        "category": "Legislação / ISS",
        "description": "Pela regra geral da LC 116/2003 (Art. 3º), o ISS é devido no município do estabelecimento prestador, exceto para os serviços listados nos incisos I a XXV (ex: construção civil 7.02/7.05, vigilância, limpeza, eventos 12.xx), nos quais o imposto é devido no local da prestação.",
        "solution": "Informe corretamente o código IBGE do município de incidência (cMunFG / MunicipioIncidencia) para evitar rejeição ou bitributação.",
        "source_url": "https://www.planalto.gov.br/ccivil_03/leis/lcp/lcp116.htm",
    },
    {
        "code": "CT-e (Modelo 57) - Ajuste SINIEF 09/2007",
        "title": "Regras de Emissão e Validação do CT-e (Conhecimento de Transporte Eletrônico)",
        "doc_type": "CT-e",
        "category": "MOC / Transporte",
        "description": "O CT-e modelo 57 acoberta prestações de serviço de transporte de cargas (rodoviário, aéreo, aquaviário, ferroviário, dutoviário). Exige chave de acesso de 44 dígitos, vínculo com NF-e transportada (<infNFe>) e, quando aplicável, emissão de MDF-e.",
        "solution": "Valide os dados do remetente, destinatário, tomador do serviço (toma3/toma4), CFOP de transporte (5351-5359 / 6351-6359) e chaves das NF-es vinculadas.",
        "source_url": "https://www.confaz.fazenda.gov.br/legislacao/ajustes/2007/aj_009_07",
    },
    {
        "code": "CT-e OS (Modelo 67) - Ajuste SINIEF 36/2019",
        "title": "Diferença entre CT-e (57) e CT-e OS (67 - Outros Serviços)",
        "doc_type": "CT-e OS",
        "category": "MOC / Transporte",
        "description": "O CT-e OS (modelo 67) é obrigatório para transporte de pessoas/passageiros (fretamento/turismo), transporte de valores e excesso de bagagem, substituindo a antiga Nota Fiscal de Serviço de Transporte (modelo 7).",
        "solution": "Utilize o modelo 67 no leiaute específico de CT-e OS, informando os dados do tomador, percurso (UFIni/UFFim) e seguro obrigatório quando aplicável.",
        "source_url": "https://www.cte.fazenda.gov.br/portal/",
    },
]


def run_faq_scraper() -> dict[str, Any]:
    """Popula e atualiza a base de conhecimento de erros e FAQs fiscais."""
    now = time.time()
    inserted = 0
    with get_conn() as conn:
        cols = {row["name"] for row in conn.execute("PRAGMA table_info(fiscal_faqs)").fetchall()}
        if "legal_basis" not in cols:
            conn.execute("ALTER TABLE fiscal_faqs ADD COLUMN legal_basis TEXT NOT NULL DEFAULT ''")

        for item in SEED_FAQS:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO fiscal_faqs
                    (code, title, doc_type, category, description, solution, source_url, legal_basis, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    item["code"],
                    item["title"],
                    item["doc_type"],
                    item["category"],
                    item["description"],
                    item["solution"],
                    item["source_url"],
                    item.get("legal_basis", "Ajuste SINIEF 07/05 / Manual de Orientação do Contribuinte (MOC)"),
                    now,
                ),
            )
            inserted += cur.rowcount

    return {
        "status": "ok",
        "total_processed": len(SEED_FAQS),
        "new_inserted": inserted,
    }


def list_faqs(query: str = "", category: str = "") -> list[dict[str, Any]]:
    """Lista e filtra FAQs e erros fiscais."""
    with get_conn() as conn:
        sql = "SELECT id, code, title, doc_type, category, description, solution, source_url, legal_basis FROM fiscal_faqs WHERE 1=1"
        params: list[Any] = []
        if category and category != "ALL":
            sql += " AND category = ?"
            params.append(category)
        if query:
            like = f"%{query.strip()}%"
            sql += " AND (code LIKE ? OR title LIKE ? OR description LIKE ? OR solution LIKE ?)"
            params.extend([like, like, like, like])
        sql += " ORDER BY id ASC"
        rows = conn.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


def _ask_gemini(question: str, context_blocks: list[str]) -> str | None:
    """Consulta a API do Gemini usando o contexto local (FAQs, NTs e cClassTrib)."""
    api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if not api_key:
        return None

    context_text = "\n\n".join(context_blocks[:6]) if context_blocks else "Sem contexto local específico."
    prompt = (
        "Você é um especialista fiscal brasileiro (NF-e, NFC-e, NFS-e, SEFAZ e Reforma Tributária IBS/CBS - LC 214/2025).\n"
        "Responda à dúvida do usuário de forma clara e objetiva, sempre citando a **Base legal** e a **Fonte** quando disponíveis.\n\n"
        f"Contexto da base local (FAQs, Notas Técnicas e cClassTrib):\n{context_text}\n\n"
        f"Pergunta do usuário: {question}"
    )
    model = os.getenv("GEMINI_MODEL", "gemini-3.8-flash").strip() or "gemini-3.8-flash"
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    try:
        with httpx.Client(timeout=15) as client:
            resp = client.post(
                url,
                json={"contents": [{"parts": [{"text": prompt}]}]},
            )
            resp.raise_for_status()
            data = resp.json()
        return data["candidates"][0]["content"]["parts"][0]["text"].strip()
    except Exception:
        return None


OFFICIAL_LEGISLATION_INDEX: list[dict[str, str]] = [
    {
        "keywords": "ibs cbs reforma tributaria lc 214 cclasstrib cindop split payment",
        "title": "Lei Complementar nº 214/2025 — Institui IBS, CBS e Imposto Seletivo",
        "url": "https://www.planalto.gov.br/ccivil_03/leis/lcp/Lcp214.htm",
        "snippet": "Regulamenta a Reforma Tributária do Consumo (IBS, CBS, IS, regimes específicos e Split Payment).",
        "official": "1",
    },
    {
        "keywords": "nfe nfce ajuste sinief 07 2005 moc rejeicao chave acesso",
        "title": "Ajuste SINIEF 07/2005 — Institui a Nota Fiscal Eletrônica (NF-e)",
        "url": "https://www.confaz.fazenda.gov.br/legislacao/ajustes/2005/aj_007_05",
        "snippet": "Norma nacional do CONFAZ que disciplina a emissão, autorização, cancelamento e inutilização da NF-e.",
        "official": "1",
    },
    {
        "keywords": "icms cst csosn lei kandir lc 87 1996 reducao base calculo st",
        "title": "Lei Complementar nº 87/1996 (Lei Kandir) — Normas Gerais do ICMS",
        "url": "https://www.planalto.gov.br/ccivil_03/leis/lcp/lcp87.htm",
        "snippet": "Dispõe sobre o imposto dos Estados e do Distrito Federal sobre operações relativas à circulação de mercadorias (ICMS).",
        "official": "1",
    },
    {
        "keywords": "difal ec 87 2015 lc 190 2022 nao contribuinte interestadual",
        "title": "Lei Complementar nº 190/2022 — Regulamenta o DIFAL (EC 87/2015)",
        "url": "https://www.planalto.gov.br/ccivil_03/leis/lcp/lcp190.htm",
        "snippet": "Altera a Lei Kandir para regulamentar a cobrança do ICMS nas operações interestaduais destinadas a consumidor final não contribuinte.",
        "official": "1",
    },
    {
        "keywords": "nfse iss lc 116 2003 rps retencao servico municipio",
        "title": "Lei Complementar nº 116/2003 — Imposto Sobre Serviços (ISS / NFS-e)",
        "url": "https://www.planalto.gov.br/ccivil_03/leis/lcp/lcp116.htm",
        "snippet": "Lista de serviços tributáveis pelo ISS, regras de local de incidência (Art. 3º) e retenção na fonte (Art. 6º).",
        "official": "1",
    },
    {
        "keywords": "cte cteos modelo 57 67 transporte ajuste sinief 09 2007 36 2019",
        "title": "Ajuste SINIEF 09/2007 — Conhecimento de Transporte Eletrônico (CT-e / CT-e OS)",
        "url": "https://www.confaz.fazenda.gov.br/legislacao/ajustes/2007/aj_009_07",
        "snippet": "Institui o CT-e (modelo 57) e o CT-e OS (modelo 67) para acobertar prestações de serviços de transporte.",
        "official": "1",
    },
    {
        "keywords": "pis cofins csll csrf retencao lei 10833 2003",
        "title": "Lei nº 10.833/2003 — Retenção de PIS, COFINS e CSLL (CSRF 4,65%)",
        "url": "https://www.planalto.gov.br/ccivil_03/leis/2003/l10.833.htm",
        "snippet": "Estabelece a retenção na fonte de CSLL, COFINS e PIS/PASEP sobre pagamentos de serviços profissionais entre PJs.",
        "official": "1",
    },
]


def _search_web_legislation(question: str, limit: int = 3) -> list[dict[str, str]]:
    """Busca referências em portais tributários e na base oficial de legislações vigentes."""
    from app.agent.web_search import _TAX_SITE_FILTER, _clean_ddg_href, is_tax_consultation_url

    query = f"{question.strip()} legislação tributária Brasil {_TAX_SITE_FILTER}"
    url = f"https://html.duckduckgo.com/html/?q={urllib.parse.quote_plus(query)}"
    headers = {
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    }
    results: list[dict[str, str]] = []
    try:
        with httpx.Client(follow_redirects=True, timeout=4, headers=headers) as client:
            resp = client.get(url)
            if resp.status_code == 200:
                tree = html.fromstring(resp.text)
                for node in tree.xpath("//div[contains(@class, 'result')]")[:8]:
                    title_el = node.xpath(".//a[contains(@class, 'result__a')]")
                    snippet_el = node.xpath(".//*[contains(@class, 'result__snippet')]")
                    if not title_el:
                        continue
                    title = " ".join(title_el[0].text_content().split())
                    href = _clean_ddg_href(title_el[0].get("href") or "")
                    snippet = " ".join(snippet_el[0].text_content().split()) if snippet_el else ""
                    if not title or not href or not is_tax_consultation_url(href):
                        continue
                    is_official = any(dom in href.lower() for dom in ("gov.br", "planalto.gov.br", "fazenda", "confaz", "receita"))
                    results.append({"title": title, "url": href, "snippet": snippet, "official": "1" if is_official else "0"})
    except Exception:
        pass

    q_tokens = [t for t in question.lower().replace("?", "").split() if len(t) >= 2]
    for item in OFFICIAL_LEGISLATION_INDEX:
        if any(t in item["keywords"] or t in item["title"].lower() for t in q_tokens):
            results.append({k: v for k, v in item.items() if k != "keywords"})

    # Método gratuito 2: LexML Brasil (Portal oficial de legislação brasileira - SRU)
    try:
        lex_url = f"https://www.lexml.gov.br/busca/SRU?operation=searchRetrieve&version=1.1&maximumRecords=3&query={urllib.parse.quote_plus(question.strip())}"
        with httpx.Client(follow_redirects=True, timeout=3) as client:
            lex_resp = client.get(lex_url)
            if lex_resp.status_code == 200 and "<srw:record>" in lex_resp.text:
                from lxml import etree

                root = etree.fromstring(lex_resp.content)
                for rec in root.xpath("//*[local-name()='recordData']")[:3]:
                    titles = rec.xpath(".//*[local-name()='title']/text()")
                    urns = rec.xpath(".//*[local-name()='urn']/text()")
                    if titles and urns:
                        results.append({
                            "title": f"LexML: {titles[0][:120]}",
                            "url": f"https://www.lexml.gov.br/urn/{urns[0]}",
                            "snippet": "Legislação oficial indexada no LexML Brasil.",
                            "official": "1",
                        })
    except Exception:
        pass

    results.sort(key=lambda r: r["official"], reverse=True)
    return results[:limit]


def answer_fiscal_question(question: str) -> dict[str, Any]:
    """Responde perguntas fiscais usando FAQs, Notas Técnicas, cClassTrib e Gemini (se configurado)."""
    q = question.strip().lower()
    if not q:
        return {
            "answer": "Digite uma dúvida, código de rejeição (ex: 204, 539, 610) ou tema da Reforma Tributária.",
            "matches": [],
        }

    all_faqs = list_faqs()
    scored: list[tuple[int, dict[str, Any]]] = []
    tokens = [t for t in q.replace("?", "").replace(",", "").split() if len(t) >= 2]

    for faq in all_faqs:
        haystack = f"{faq['code']} {faq['title']} {faq['category']} {faq['description']} {faq['solution']}".lower()
        score = sum(3 if t in faq["code"].lower() else 1 for t in tokens if t in haystack)
        if score > 0:
            scored.append((score, faq))

    scored.sort(key=lambda x: x[0], reverse=True)
    top_matches = [item[1] for item in scored[:3]]

    nt_matches = list_technical_notes(query=q, limit=3)
    is_legacy_tax = any(k in q for k in ("icms", "ipi", "pis", "cofins", "csosn")) and not any(
        k in q for k in ("ibs", "cbs", "reforma", "cclasstrib", "cindop")
    )
    reforma_matches = [] if is_legacy_tax else search_reforma(query=q)[:3]
    cfop_matches = search_cfop(query=q)[:2]
    nfse_matches = search_nfse_services(query=q)[:2]
    ncm_matches = (
        search_ncm(query=q, use_live_api=False).get("items", [])[:2]
        if (any(t.isdigit() and len(t) >= 4 for t in tokens) or "ncm" in q)
        else []
    )
    web_matches = _search_web_legislation(question, limit=3)

    context_blocks: list[str] = []
    for m in top_matches:
        context_blocks.append(
            f"[FAQ {m['code']}] {m['title']}: {m['description']} | Solução: {m['solution']} | Base legal: {m.get('legal_basis', '')}"
        )
    for nt in nt_matches:
        context_blocks.append(
            f"[Nota Técnica {nt.get('code', '')}] {nt.get('title', '')}: {nt.get('summary', '')} | PDF: {nt.get('url', '')}"
        )
    for r in reforma_matches:
        context_blocks.append(
            f"[cClassTrib {r.get('cClassTrib', '')} | CST {r.get('cst', '')}] {r.get('operacao', '')} | Base legal: {r.get('base_legal', '')}"
        )
    for c in cfop_matches:
        context_blocks.append(f"[CFOP {c['code']}] ({c['type']}) {c['description']}")
    for s in nfse_matches:
        context_blocks.append(f"[NFS-e {s['code']}] (NBS {s['nbs']} | cIndOp {s['cIndOp']}) {s['description']}")
    for n in ncm_matches:
        context_blocks.append(f"[NCM {n['code']}] {n['description']}")
    for w in web_matches:
        tag = "Legislação/Oficial" if w["official"] == "1" else "Web"
        context_blocks.append(f"[{tag}] {w['title']}: {w['snippet']} | Fonte: {w['url']}")

    gemini_answer = _ask_gemini(question, context_blocks)
    if gemini_answer:
        return {
            "answer": gemini_answer,
            "matches": top_matches,
        }

    if not top_matches and not nt_matches and not reforma_matches and not cfop_matches and not nfse_matches and not ncm_matches and not web_matches:
        return {
            "answer": (
                "Não encontrei uma correspondência exata na base local. "
                "Tente buscar pelo código numérico da rejeição (ex: 204, 215, 610, 938) "
                "ou termos como 'IBS', 'CBS', 'cClassTrib', 'NCM', 'ICMS' ou 'RPS'."
            ),
            "matches": [],
        }

    parts: list[str] = []
    sources: list[tuple[str, str]] = []

    if top_matches:
        best = top_matches[0]
        parts.append(f"**{best['code']} — {best['title']}**\n\n{best['description']}\n\n**Solução recomendada:** {best['solution']}")
        if best.get("source_url"):
            sources.append((best["code"], best["source_url"]))

    for c in cfop_matches:
        parts.append(f"**CFOP {c['code']}** ({c['type']}): {c['description']}")
    for s in nfse_matches:
        parts.append(f"**Serviço NFS-e {s['code']}** (NBS `{s['nbs']}` | cIndOp `{s['cIndOp']}`): {s['description']}")
    for n in ncm_matches:
        parts.append(f"**NCM {n['code']}**: {n['description']}")
    for r in reforma_matches:
        parts.append(f"**cClassTrib `{r.get('cClassTrib', '')}` (CST `{r.get('cst', '')}`):** {r.get('operacao', '')}")
    for nt in nt_matches:
        parts.append(f"**{nt.get('code', 'Nota Técnica')}:** {nt.get('title', '')}")
        if nt.get("url"):
            sources.append((nt.get("code", "Nota Técnica"), nt["url"]))
    for w in web_matches:
        sources.append((w["title"], w["url"]))

    if sources:
        unique_sources = list(dict.fromkeys(sources))
        src_lines = [f"- [{title}]({url})" for title, url in unique_sources[:5]]
        parts.append("**Fontes consultadas:**\n" + "\n".join(src_lines))

    return {
        "answer": "\n\n".join(parts),
        "matches": top_matches,
    }
