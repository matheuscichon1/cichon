# Revisor Automático de Notas Fiscais (`cichon`)

Aplicação Web e API em Python (**FastAPI** + **lxml**) para revisão automática de erros estruturais, cadastrais, fiscais e matemáticos em arquivos XML de **NF-e (modelo 55)**, **NFC-e (modelo 65)** e **NFS-e (ABRASF / Padrão Nacional)**.

## Funcionalidades

- **Detecção automática de layout:** identifica NF-e, NFC-e e NFS-e a partir do XML.
- **Validação estrutural e XSD:** verifica blocos obrigatórios, protocolo de autorização (`protNFe`) e permite validar contra um arquivo `.xsd` enviado no upload.
- **Identificação e cadastros:** valida dígitos verificadores de CNPJ, CPF e da chave de acesso (44 dígitos, módulo 11), além de cruzar UF, CNPJ, modelo, série e número da chave com o corpo da nota.
- **Regras fiscais:** confere formato de NCM, coerência de CFOP (`tpNF`, `idDest`, UF emitente/destinatário), origem, CST/CSOSN frente ao CRT e CSTs de IPI/PIS/COFINS.
- **Conferência matemática:** valida `qCom × vUnCom = vProd`, cálculo de ICMS por item, somatórios de `ICMSTot`, composição de `vNF` e, na NFS-e, cálculo de ISS e `ValorLiquidoNfse`.
- **Interface Web integrada:** upload drag-and-drop de múltiplos XMLs, exemplos prontos para teste, filtro por severidade (`critico`, `alerta`, `info`) e exportação em **JSON** e **CSV**.
- **Autenticação:** cadastro, login e recuperação de senha por email (link expira em 1 hora). A interface e a API de revisão exigem login.

## Como executar

Instale as dependências com `uv`:

```bash
uv sync
```

Copie o arquivo de variáveis de ambiente e configure o servidor de email (veja a seção abaixo):

```bash
cp .env.example .env
```

Inicie o servidor Web:

```bash
uv run --env-file .env uvicorn app.main:app --reload
```

Acesse no navegador:

- Interface Web: http://127.0.0.1:8000 (redireciona para `/login` se não autenticado)
- Documentação interativa da API (Swagger): http://127.0.0.1:8000/docs

## Configurando o envio de email (recuperação de senha)

O projeto usa SMTP para enviar o email de redefinição de senha. Recomendamos o
**[Brevo](https://www.brevo.com)** (antigo Sendinblue), que tem plano gratuito de
300 emails/dia sem precisar de cartão de crédito:

1. Crie uma conta gratuita em brevo.com.
2. Em **SMTP & API → SMTP**, copie o host, a porta, o login e a senha mestra (master password).
3. Em **Remetentes**, cadastre e verifique o email que vai aparecer como remetente.
4. Preencha as variáveis `SMTP_*` no seu `.env` (veja `.env.example` para o modelo completo).

Se o SMTP não for configurado, os emails de recuperação de senha são apenas
registrados no log do servidor (modo de desenvolvimento), para não travar o
fluxo localmente.

## Testes

```bash
uv run pytest
```

## Deploy automático por Docker Registry + SSH

Cada push na branch `master` gera e publica uma imagem no GHCR e faz o deploy em um servidor SSH.
Configure os seguintes secrets no GitHub em **Settings → Secrets and variables → Actions**:

- `DEPLOY_SSH_HOST`: endereço do servidor.
- `DEPLOY_SSH_USER`: usuário SSH com acesso ao Docker.
- `DEPLOY_SSH_KEY`: chave privada SSH.
- `DEPLOY_SSH_PASSPHRASE`: frase da chave SSH, se houver.
- `DEPLOY_SSH_PORT`: porta SSH (opcional; padrão `22`).
- `GHCR_USERNAME`: usuário do GitHub autorizado a baixar a imagem.
- `GHCR_TOKEN`: token GitHub com acesso ao pacote.
- `DEPLOY_CONTAINER_NAME`: nome do container (opcional; padrão `cichon`).
- `DEPLOY_HOST_PORT`: porta publicada no servidor (opcional; padrão `8000`).
- `DEPLOY_ENV_FILE`: arquivo `.env` no servidor (opcional; padrão `/opt/cichon/.env`).

## Referências fiscais locais e importação de legislação

O projeto mantém regras federais de referência separadas dos dados que dependem de norma estadual ou municipal:

- `app/data/icms_reference.json`: regras interestaduais gerais (Resoluções do Senado nº 22/1989 e nº 13/2012) e registros estaduais explicitamente pendentes;
- `app/data/mva_reference.json`: registros MVA vazios até a importação de Convênio/Protocolo e norma estadual aplicáveis;
- `app/data/iss_municipal_reference.json`: faixa federal do ISS (2% a 5%, LC nº 116/2003, art. 8º-A), sem presumir alíquota municipal ou retenção;
- `app/data/*_template.csv`: cabeçalhos canônicos dos arquivos de entrada. O catálogo de serviços disponível é parcial; consulte a cobertura informada pela API.

Importe um arquivo CSV, JSON (`[...registros...]` ou `{"records":[...]}`) ou XML simples com elementos de registro repetidos. Use os modelos em `app/data` como esquema. Exemplo:

```bash
uv run python scripts/import_fiscal_tables.py --dataset mva --input mva_oficial.csv --dry-run
uv run python scripts/import_fiscal_tables.py --dataset mva --input mva_oficial.csv
uv run python scripts/import_fiscal_tables.py --dataset iss --input iss_municipal.csv
uv run python scripts/import_fiscal_tables.py --dataset icms-uf --input icms_uf.csv
```

O importador exige fonte legal, valida códigos, percentuais e vigência, usa `Decimal`, rejeita chaves duplicadas no lote e grava o JSON atomicamente. Reimportar a mesma chave e vigência é idempotente. Como a origem não é consultada/assinada pelo importador, os dados ficam como `importado_pendente_conferencia` até revisão humana. As referências estão disponíveis, com autenticação, em `/api/fiscal-reference/icms`, `/api/fiscal-reference/mva` e `/api/fiscal-reference/iss`.
