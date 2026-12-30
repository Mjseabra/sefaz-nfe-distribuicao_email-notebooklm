# SEFAZ NF-e v2 — Monitoramento Simplificado e Distribuição Automática

Sistema simplificado para detecção de publicações oficiais no Portal da NF-e (SEFAZ), triagem e aprovação manual via Telegram/Hermes, armazenamento otimizado no Google Drive e distribuição automática por e-mail SMTP com anexos originais.

> **Integração com Gemini Notebook (NotebookLM) agora é manual.**
> Não existe uma ferramenta/API nativa estável para indexação automática no Gemini Notebook. Na arquitetura v1, a automação baseada em cookies/sessão causava interrupções frequentes no pipeline (expiração de sessão e redirecionamentos para login). Na **v2**, o fluxo elimina essa dependência para ganhar agilidade e confiabilidade: os documentos aprovados são salvos prontos no Google Drive (inclusive planilhas convertidas para Google Sheets e ZIPs `.xsd` consolidados em Markdown `.md`) para adição manual como fonte no Gemini Notebook.

---

## O que mudou da v1 para a v2

| Aspecto | v1 (legado em `legacy/v1-notebooklm/`) | v2 (atual) |
|---|---|---|
| **Orquestração** | n8n (54 nós) + daemon Python + catálogo JSON + cron de polling | **n8n único (36 nós)** + Data Table nativa `SEFAZ_NFe_V2` |
| **Deduplicação** | Regex de catálogo externo (sujeito a falsos positivos) | `href` exato na Data Table + janela de **7 dias** |
| **Tipos de arquivo** | Foco em PDF | **PDF, XML, planilhas (`.xlsx/.xls/.ods/.csv`) e `.zip` com `.xsd`** |
| **Armazenamento Drive** | Upload bruto | Planilhas → **Google Sheets**; ZIP com `.xsd` → **Markdown único (`.md`)**; demais → original |
| **Gemini Notebook** | Automatizado via cookies (instável, interrompia o fluxo) | **Manual** (selecionar arquivos direto da pasta do Google Drive) |
| **Manutenção** | Watchdog, timers systemd e renovação de cookies | Zero daemon externo, zero gestão de cookies |

---

## Arquitetura da Solução (v2)

```mermaid
flowchart TD
  subgraph DET["Fluxo A — Detecção (POST /webhook/alerta-zen)"]
    SEFAZ["Portal SEFAZ NF-e\n(ChangeDetection.io)"]
    SEFAZ --> DL_PG["Baixar Página SEFAZ\n(n8n HTTP Request)"]
    DL_PG --> EXT["Extrair Links Recentes\n(últimos 7 dias)"]
    EXT --> DEDUP["Deduplicar por href\n(Data Table SEFAZ_NFe_V2)"]
    DEDUP --> SAVE_P["Salvar Lote Pendente\n(status = pending)"]
    SAVE_P --> TG["Notificar Telegram\n(aprova / aprova 1 e 2 / ignora)"]
  end

  subgraph DEC["Fluxo B — Decisão e Entrega (POST /webhook/nfe-v2-decisao)"]
    HERMES["Hermes Agent\n(Header Auth)"] --> ROUTE{"Ação\n(list | ignore | approve)"}
    ROUTE -->|list| RESP["Responder JSON ao Hermes"]
    ROUTE -->|ignore| IG["Marcar como ignored\nna Data Table"] --> RESP
    ROUTE -->|approve| DL_F["Baixar Arquivo(s) SEFAZ\ne Normalizar Extensão"]
    DL_F --> TIPO{"Tipo de Arquivo"}
    TIPO -->|Planilha| GS["Upload + Converter\npara Google Sheets"]
    TIPO -->|ZIP com .xsd| MD["Descompactar e Consolidar\nem Markdown (.md)"]
    TIPO -->|Outros| ORI["Upload Original\nno Google Drive"]
    GS --> MERGE["Unir Resultados Drive"]
    MD --> MERGE
    ORI --> MERGE
    MERGE --> SMTP["Enviar E-mail SMTP HTML\n(anexos originais)"]
    SMTP --> UPD["Atualizar Status\n(approved / ignored)"] --> RESP
  end

  subgraph MAN["Etapa Manual — Gemini Notebook"]
    NB["Abrir Google Drive e adicionar\nfontes selecionadas ao Gemini Notebook"]
  end

  TG -.->|"Resposta do operador"| HERMES
  MERGE -.->|"Arquivos prontos no Drive"| NB
```

---

## Como usar com o Gemini Notebook (Fluxo Manual)

1. Ao receber o alerta no Telegram, responda ao Hermes com `aprova`, `aprova 1 e 2` ou `ignora`.
2. Após a aprovação, o n8n automaticamente:
   - sobe os arquivos na pasta configurada do Google Drive (`.xlsx/.xls/.ods/.csv` convertidos para **Google Sheets**; pacotes `.zip` com `.xsd` consolidados em **`.md`**);
   - envia o e-mail SMTP com os arquivos **originais** anexados.
3. Abra o **Gemini Notebook** e adicione manualmente as novas fontes direto da pasta do Google Drive.

---

## Estrutura do Repositório

- **`workflow_sefaz_nfe_v2_sanitized.json`** — Workflow n8n v2 completo (36 nós, **sanitizado** para uso público com placeholders de credenciais, IDs e e-mails).
- **`docs/SEFAZ_NFe_V2_RELATORIO_TECNICO.md`** — Documentação técnica detalhada da v2 com fluxograma Mermaid nó-a-nó (`flowchart TD`), inventário dos 36 nós e pontos de atenção.
- **`legacy/v1-notebooklm/`** — Arquivos legados da arquitetura v1 (`notebooklm_receiver.py`, `alerta_zen_atual.json`, guia de cookies e relatórios anteriores) mantidos apenas para referência histórica e rollback.
- **`changedetection/`**, **`hermes/`**, **`ops/`**, **`specs/`**, **`tests/`** — Configurações auxiliares, scripts do gatekeeper Hermes, especificações e suíte de testes da base original.

---

## Como Importar o Workflow v2 no n8n

1. Importe `workflow_sefaz_nfe_v2_sanitized.json` na sua instância n8n.
2. Crie ou associe suas credenciais:
   - `Telegram account` (`CREDENTIAL_TELEGRAM_ID`)
   - `NFE Hermes Webhook` (`CREDENTIAL_HEADER_AUTH_ID` — Header Auth)
   - `Google Drive account` (`CREDENTIAL_GDRIVE_ID`)
   - `SMTP account` (`CREDENTIAL_SMTP_ID`)
3. Substitua os placeholders:
   - `SEFAZ_DATA_TABLE_ID` (Data Table `SEFAZ_NFe_V2` com colunas `href`, `title`, `portal`, `pubDate`, `batchId`, `itemIndex`, `status`)
   - `GOOGLE_DRIVE_FOLDER_ID` (pasta destino no Google Drive)
   - `TELEGRAM_CHAT_ID` (chat autorizado no Telegram)
   - `remetente@exemplo.com.br` e `destinatario1@exemplo.com.br,destinatario2@exemplo.com.br`
   - Branding e assinatura HTML no nó `Preparar Email SMTP`.
4. Publique/ative o workflow e aponte o webhook do ChangeDetection.io para `POST /webhook/alerta-zen`.

---

## Segurança e Sanitização

Este repositório é **público**. Antes do commit, o workflow exportado e os documentos da v2 foram sanitizados para não expor:
- senhas, tokens, bot tokens ou cookies de sessão;
- e-mails pessoais ou corporativos;
- `chatId` real do Telegram;
- IDs reais de pastas do Google Drive, Data Tables ou credenciais do n8n;
- assinatura corporativa com links/imagens pessoais.
