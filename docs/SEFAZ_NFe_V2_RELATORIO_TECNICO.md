# Relatório Técnico — SEFAZ NF-e v2 – Monitoramento Simples

> **Versão documentada:** draft n8n exportado e sanitizado em `30/12/2026` (`workflow_sefaz_nfe_v2_sanitized.json`)
> **Total de nós:** 36
> **Gatilhos:** 2 webhooks (`POST /webhook/alerta-zen` e `POST /webhook/nfe-v2-decisao`)
> **Observação:** IDs reais, e-mails, `chatId` e credenciais foram substituídos por placeholders para publicação neste repositório público.

## 1. Motivação da Simplificação (v1 → v2)

Na arquitetura v1, a indexação no **Gemini Notebook (NotebookLM)** dependia de automação não oficial via cookies/sessão (`notebooklm_receiver.py` + watchdog + timers systemd). Como não há ferramenta/API nativa estável para essa integração, a expiração de sessão interrompia recorrentemente o fluxo e deixava lotes travados.

A **v2** remove o daemon externo, o catálogo JSON paralelo, o cron de polling e a automação de cookies:
- mantém deduplicação simples por `href` + janela de **7 dias** em Data Table nativa do n8n (`SEFAZ_NFe_V2`);
- entrega arquivos já preparados no Google Drive (planilhas convertidas para Google Sheets e pacotes `.zip` com `.xsd` consolidados em Markdown único);
- transfere a inclusão de fontes no **Gemini Notebook** para uma etapa **manual**, eliminando interrupções operacionais.

## 2. Arquitetura (Fluxo A + Fluxo B)

1. **Fluxo A — Detecção (`POST /webhook/alerta-zen`):**
   Recebe evento do ChangeDetection.io, baixa o HTML do portal SEFAZ (`allowUnauthorizedCerts: true`), extrai links `exibirArquivo` com data nos últimos **7 dias** (`daysDiff ∈ [-1, 7]`), deduplica contra `SEFAZ_NFe_V2` pelo `href`, gera um `batchId` (`NFE-YYYYMMDD-HHMM-XXXX`), grava como `pending` e envia mensagem HTML no Telegram instruindo resposta ao Hermes (`aprova`, `aprova 1 e 2` ou `ignora`).
2. **Fluxo B — Decisão e Entrega (`POST /webhook/nfe-v2-decisao`):**
   Protegido por `headerAuth` (`NFE Hermes Webhook`). Suporta as ações `list`, `ignore` e `approve`:
   - `list`: devolve lotes pendentes em JSON.
   - `ignore`: marca itens selecionados como `ignored` na tabela e responde HTTP `200`.
   - `approve`: baixa os arquivos oficiais, normaliza extensão/nome e roteia por tipo:
     - **Planilha (`.xlsx/.xls/.ods/.csv`):** sobe no Drive, copia convertendo para Google Sheets e move o arquivo bruto para a lixeira.
     - **ZIP (`.zip`):** descompacta, consolida arquivos `.xsd` em um único Markdown (`.md`) e sobe no Drive (fallback: sobe o ZIP original se não houver `.xsd`).
     - **Outros (PDF, XML, etc.):** sobe o arquivo original no Drive.
     Após `Merge`, envia **um único e-mail SMTP HTML** com os binários originais anexados, atualiza status na Data Table (`approved` / `ignored` para não selecionados) e responde ao Hermes.

## 3. Placeholders e Credenciais

| Recurso / Credencial | Placeholder no JSON Sanitizado |
|---|---|
| Data Table `SEFAZ_NFe_V2` | `SEFAZ_DATA_TABLE_ID` |
| Pasta Google Drive destino | `GOOGLE_DRIVE_FOLDER_ID` |
| Chat ID Telegram | `TELEGRAM_CHAT_ID` |
| Remetente SMTP | `remetente@exemplo.com.br` |
| Destinatários SMTP | `destinatario1@exemplo.com.br,destinatario2@exemplo.com.br` |
| Credencial Telegram | `Telegram account` (`CREDENTIAL_TELEGRAM_ID`) |
| Credencial Header Auth | `NFE Hermes Webhook` (`CREDENTIAL_HEADER_AUTH_ID`) |
| Credencial Google Drive | `Google Drive account` (`CREDENTIAL_GDRIVE_ID`) |
| Credencial SMTP | `SMTP account` (`CREDENTIAL_SMTP_ID`) |

## 4. Fluxograma Mermaid Detalhado (`flowchart TD`)

```mermaid
flowchart TD
  %% FLUXO A: DETECÇÃO
  WHA(["Webhook ChangeDetection\nPOST /alerta-zen"])
  WHA --> DL_PG["Baixar Pagina SEFAZ\n(GET allowUnauthorizedCerts)"]
  DL_PG --> EXT_IT["Extrair Itens Recentes\n(links exibirArquivo, últimos 7 dias)"]
  EXT_IT --> DT_GET["Ler Links Ja Vistos\n(Data Table SEFAZ_NFe_V2)"]
  DT_GET --> FLT_N["Filtrar Novos e Montar Lote\n(batchId NFE-YYYYMMDD-HHMM-XXXX)"]
  FLT_N --> DT_INS["Salvar Pendentes na Tabela\n(status='pending')"]
  DT_INS --> MSG_TG["Montar Mensagem Telegram"]
  MSG_TG --> TG_A(["Notificar Telegram\n(TELEGRAM_CHAT_ID)"])

  %% FLUXO B: DECISÃO
  WHB(["Webhook Decisao Hermes\nPOST /nfe-v2-decisao (headerAuth)"])
  WHB --> DT_PEND["Buscar Pendentes na Tabela\n(status='pending')"]
  DT_PEND --> RES_LOT["Resolver Lote e Acao\n(list | ignore | approve)"]
  RES_LOT --> SW_DEC{"Rotear Decisao\n(Switch)"}

  SW_DEC -->|respond| RESP_H(["Responder Hermes\n(JSON)"])

  SW_DEC -->|ignore| EXP_IG["Expandir Ignorados"]
  EXP_IG --> DT_IG["Marcar Ignorados na Tabela\n(status='ignored')"]
  DT_IG --> MSG_IG["Montar Resposta Ignorado"]
  MSG_IG --> RESP_H

  SW_DEC -->|approve| EXP_AP["Expandir Aprovados"]
  EXP_AP --> DL_ARQ["Baixar Arquivo SEFAZ\n(binary.arquivo)"]
  DL_ARQ --> NORM["Normalizar Arquivo e Extensao\n(spreadsheet | zip | other)"]
  NORM --> SW_TIPO{"Rotear Tipo de Arquivo\n(Switch)"}

  %% BRANCH PLANILHA
  SW_TIPO -->|spreadsheet| UP_PL["Upload Planilha Drive"]
  UP_PL --> CONV_GS["Converter para Google Sheets\n(Drive API v3 copy)"]
  CONV_GS --> DEL_RAW["Remover Planilha Bruta\n(trashed: true)"]
  DEL_RAW --> OUT_GS["Saida Planilha Convertida"]
  OUT_GS --> MERGE["Unir Resultados Drive\n(Merge 3 entradas)"]

  %% BRANCH ZIP
  SW_TIPO -->|zip| UNZIP["Descompactar ZIP\n(prefix zip_)"]
  UNZIP --> XSD_MD["Consolidar XSD em Markdown\n(fallback ZIP original)"]
  XSD_MD --> UP_MD["Upload MD no Drive"]
  UP_MD --> OUT_MD["Saida ZIP Markdown"]
  OUT_MD --> MERGE

  %% BRANCH OUTROS
  SW_TIPO -->|other| UP_OT["Upload Google Drive"]
  UP_OT --> OUT_OT["Saida Arquivo Original"]
  OUT_OT --> MERGE

  %% ENVIO FINAL
  MERGE --> PREP_EM["Preparar Email SMTP\n(HTML + assinatura + anexos)"]
  PREP_EM --> SMTP["Enviar Email SMTP"]
  SMTP --> PREP_ST["Preparar Status Pos Envio\n(approved / ignored)"]
  PREP_ST --> DT_UPD["Atualizar Status na Tabela"]
  DT_UPD --> MSG_AP["Montar Resposta Aprovado"]
  MSG_AP --> RESP_H
```

## 5. Inventário de Nós por Estágio (36 nós)

- **Fluxo A — Detecção (8):** `Webhook ChangeDetection`, `Baixar Pagina SEFAZ` (retry `2x / 3s`), `Extrair Itens Recentes`, `Ler Links Ja Vistos`, `Filtrar Novos e Montar Lote`, `Salvar Pendentes na Tabela`, `Montar Mensagem Telegram`, `Notificar Telegram`.
- **Fluxo B — Roteamento (5):** `Webhook Decisao Hermes`, `Buscar Pendentes na Tabela`, `Resolver Lote e Acao`, `Rotear Decisao`, `Responder Hermes`.
- **Fluxo B — Ignorar (3):** `Expandir Ignorados`, `Marcar Ignorados na Tabela`, `Montar Resposta Ignorado`.
- **Fluxo B — Aprovar / Download & Roteamento (4):** `Expandir Aprovados`, `Baixar Arquivo SEFAZ` (retry `2x / 3s`), `Normalizar Arquivo e Extensao`, `Rotear Tipo de Arquivo`.
- **Branch Planilha → Google Sheets (4):** `Upload Planilha Drive`, `Converter para Google Sheets`, `Remover Planilha Bruta` (`continueRegularOutput`), `Saida Planilha Convertida`.
- **Branch ZIP (.xsd) → Markdown (4):** `Descompactar ZIP`, `Consolidar XSD em Markdown`, `Upload MD no Drive`, `Saida ZIP Markdown`.
- **Branch Outros Arquivos (2):** `Upload Google Drive`, `Saida Arquivo Original`.
- **Consolidação, SMTP e Pós-Envio (6):** `Unir Resultados Drive` (`Merge` 3 inputs), `Preparar Email SMTP`, `Enviar Email SMTP`, `Preparar Status Pos Envio`, `Atualizar Status na Tabela`, `Montar Resposta Aprovado`.

## 6. Pontos de Atenção

- **Webhook A sem autenticação:** `Webhook ChangeDetection` (`alerta-zen`) está aberto (`authentication: none`), enquanto `Webhook Decisao Hermes` usa `headerAuth`.
- **Certificado TLS:** `Baixar Pagina SEFAZ` e `Baixar Arquivo SEFAZ` usam `allowUnauthorizedCerts: true` devido à cadeia de certificados do portal SEFAZ.
- **Tratamento de erro no Fluxo B:** apenas `Remover Planilha Bruta` possui `onError: continueRegularOutput`; recomenda-se adicionar tratamento explícito caso o Drive ou SMTP apresentem instabilidade.
