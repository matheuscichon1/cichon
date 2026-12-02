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
