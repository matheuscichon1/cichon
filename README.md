# Revisor Automático de Notas Fiscais (`cichon`)

Aplicação Web e API em Python (**FastAPI** + **lxml**) para revisão automática de erros estruturais, cadastrais, fiscais e matemáticos em arquivos XML de **NF-e (modelo 55)**, **NFC-e (modelo 65)** e **NFS-e (ABRASF / Padrão Nacional)**.

## Funcionalidades

- **Detecção automática de layout:** identifica NF-e, NFC-e e NFS-e a partir do XML.
- **Validação estrutural e XSD:** verifica blocos obrigatórios, protocolo de autorização (`protNFe`) e permite validar contra um arquivo `.xsd` enviado no upload.
- **Identificação e cadastros:** valida dígitos verificadores de CNPJ, CPF e da chave de acesso (44 dígitos, módulo 11), além de cruzar UF, CNPJ, modelo, série e número da chave com o corpo da nota.
- **Regras fiscais:** confere formato de NCM, coerência de CFOP (`tpNF`, `idDest`, UF emitente/destinatário), origem, CST/CSOSN frente ao CRT e CSTs de IPI/PIS/COFINS.
- **Conferência matemática:** valida `qCom × vUnCom = vProd`, cálculo de ICMS por item, somatórios de `ICMSTot`, composição de `vNF` e, na NFS-e, cálculo de ISS e `ValorLiquidoNfse`.
- **Interface Web integrada:** upload drag-and-drop de múltiplos XMLs, exemplos prontos para teste, filtro por severidade (`critico`, `alerta`, `info`) e exportação em **JSON** e **CSV**.

## Como executar

Instale as dependências com `uv`:

```bash
uv sync
```

Inicie o servidor Web:

```bash
uv run uvicorn app.main:app --reload
```

Acesse no navegador:

- Interface Web: http://127.0.0.1:8000
- Documentação interativa da API (Swagger): http://127.0.0.1:8000/docs

## Testes

```bash
uv run pytest
```
