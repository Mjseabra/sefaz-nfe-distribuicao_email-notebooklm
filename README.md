<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="./docs/assets/banner_dark.svg" />
  <source media="(prefers-color-scheme: light)" srcset="./docs/assets/banner_light.svg" />
  <img alt="SEFAZ NF-e v2 — Monitoramento Fiscal com Triagem Humana" src="./docs/assets/banner_light.svg" width="100%" />
</picture>

<br /><br />

![n8n](https://img.shields.io/badge/n8n%20Workflow-36%20nós-E04F26?style=for-the-badge&logo=n8n&logoColor=white)
![Zero Daemon](https://img.shields.io/badge/Arquitetura-Zero%20Daemon%20%26%20Cookies-0F766E?style=for-the-badge)
![Telegram + Hermes](https://img.shields.io/badge/Aprovação-Telegram%20%2B%20Hermes-12151C?style=for-the-badge&logo=telegram&logoColor=white)
![Drive + SMTP](https://img.shields.io/badge/Entrega-Google%20Drive%20%2B%20SMTP-12151C?style=for-the-badge&logo=googledrive&logoColor=white)

<p>
  <strong><a href="#o-que-mudou-da-v1-para-a-v2">v1 → v2</a></strong> ·
  <strong><a href="#arquitetura-da-solução-v2">Arquitetura</a></strong> ·
  <strong><a href="#como-usar-com-o-gemini-notebook-fluxo-manual">Fluxo Manual</a></strong> ·
  <strong><a href="#como-importar-o-workflow-v2-no-n8n">Importar no n8n</a></strong> ·
  <strong><a href="#estrutura-do-repositório">Repositório</a></strong> ·
  <strong><a href="#segurança-e-pontos-de-atenção">Segurança</a></strong>
</p>

</div>

---

Monitoramento simplificado de publicações oficiais no **Portal da NF-e (SEFAZ)** com triagem e aprovação humana via **Telegram/Hermes**, preparação automática de documentos no **Google Drive** e distribuição por **e-mail SMTP** com anexos originais.

> [!IMPORTANT]
> **Por que o Gemini Notebook (NotebookLM) agora é manual?**
> Não existe API nativa estável para indexação automática no Gemini Notebook. Na v1, a automação via cookies/sessão interrompia o pipeline por expiração de sessão e redirecionamentos para login. Na **v2**, eliminamos essa fragilidade: os documentos aprovados são entregues prontos no Google Drive (planilhas convertidas para Google Sheets e ZIPs `.xsd` consolidados em Markdown `.md`) para seleção manual direta no Gemini Notebook.

---

## O que mudou da v1 para a v2

| Aspecto | v1 (legado em `legacy/v1-notebooklm/`) | v2 (atual) |
|---|---|---|
| **Orquestração** | n8n (54 nós) + daemon Python + catálogo JSON + cron de polling | **n8n único (36 nós)** + Data Table nativa `SEFAZ_NFe_V2` |
| **Deduplicação** | Regex de catálogo externo (sujeito a falsos positivos) | `href` exato na Data Table + janela de **7 dias** (`daysDiff ∈ [-1, 7]`) |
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

<details>
<summary><strong>Explorar inventário dos 36 nós do workflow</strong></summary>

- **Fluxo A — Detecção (8 nós):** `Webhook ChangeDetection`, `Baixar Pagina SEFAZ` (retry `2x / 3s`), `Extrair Itens Recentes`, `Ler Links Ja Vistos`, `Filtrar Novos e Montar Lote`, `Salvar Pendentes na Tabela`, `Montar Mensagem Telegram`, `Notificar Telegram`.
- **Fluxo B — Roteamento (5 nós):** `Webhook Decisao Hermes`, `Buscar Pendentes na Tabela`, `Resolver Lote e Acao`, `Rotear Decisao`, `Responder Hermes`.
- **Fluxo B — Ignorar (3 nós):** `Expandir Ignorados`, `Marcar Ignorados na Tabela`, `Montar Resposta Ignorado`.
- **Fluxo B — Download & Roteamento (4 nós):** `Expandir Aprovados`, `Baixar Arquivo SEFAZ` (retry `2x / 3s`), `Normalizar Arquivo e Extensao`, `Rotear Tipo de Arquivo`.
- **Branch Planilha → Google Sheets (4 nós):** `Upload Planilha Drive`, `Converter para Google Sheets`, `Remover Planilha Bruta` (`continueRegularOutput`), `Saida Planilha Convertida`.
- **Branch ZIP (`.xsd`) → Markdown (4 nós):** `Descompactar ZIP`, `Consolidar XSD em Markdown`, `Upload MD no Drive`, `Saida ZIP Markdown`.
- **Branch Outros Arquivos (2 nós):** `Upload Google Drive`, `Saida Arquivo Original`.
- **Consolidação, SMTP e Pós-Envio (6 nós):** `Unir Resultados Drive` (`Merge` 3 entradas), `Preparar Email SMTP`, `Enviar Email SMTP`, `Preparar Status Pos Envio`, `Atualizar Status na Tabela`, `Montar Resposta Aprovado`.

</details>

---

## Como usar com o Gemini Notebook (Fluxo Manual)

1. Ao receber o alerta no Telegram, responda ao Hermes com `aprova`, `aprova 1 e 2` ou `ignora`.
2. Após a aprovação, o n8n automaticamente:
   - sobe os arquivos na pasta configurada do Google Drive (`.xlsx/.xls/.ods/.csv` convertidos para **Google Sheets**; pacotes `.zip` com `.xsd` consolidados em **`.md`**);
   - envia o e-mail SMTP com os arquivos **originais** anexados.
3. Abra o **Gemini Notebook** e adicione manualmente as novas fontes direto da pasta do Google Drive.

---

## Como Importar o Workflow v2 no n8n

1. Importe [`workflow_sefaz_nfe_v2_sanitized.json`](./workflow_sefaz_nfe_v2_sanitized.json) na sua instância n8n.
2. Crie ou associe suas credenciais (`Telegram account`, `NFE Hermes Webhook`, `Google Drive account` e `SMTP account`).
3. Crie a Data Table `SEFAZ_NFe_V2` (`href`, `title`, `portal`, `pubDate`, `batchId`, `itemIndex`, `status`).
4. Substitua os placeholders abaixo e personalize a assinatura HTML no nó `Preparar Email SMTP`.
5. Publique/ative o workflow e aponte o webhook do ChangeDetection.io para `POST /webhook/alerta-zen`.

<details>
<summary><strong>Lista de placeholders para substituição</strong></summary>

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

</details>

---

## Estrutura do Repositório

| Caminho | O que contém |
|---|---|
| `workflow_sefaz_nfe_v2_sanitized.json` | Workflow n8n v2 completo (36 nós, sanitizado para uso público). |
| `docs/SEFAZ_NFe_V2_RELATORIO_TECNICO.md` | Relatório técnico detalhado da v2 com fluxograma Mermaid nó-a-nó e pontos de atenção. |
| `changedetection/` | Configuração dos monitores SEFAZ (`sefaz_watches.json` e README). |
| `hermes/` | Gatekeeper `nfe-gatekeeper` (`SKILL.md`, `nfe_gatekeeper.py` e pollers). |
| `ops/` | Watchdog e units systemd da base original. |
| `legacy/v1-notebooklm/` | Arquivos legados da v1 mantidos para referência histórica e rollback. |
| `specs/` & `tests/` | Especificações (`001-aprovacao-manual-nfe`) e 7 suítes de testes Python. |

---

## Segurança e Pontos de Atenção

Este repositório é **público**. Antes do commit, o workflow exportado e os documentos da v2 foram sanitizados para não expor senhas, tokens, bot tokens, cookies de sessão, e-mails pessoais/corporativos, `chatId` real, IDs reais ou assinaturas pessoais.

> [!WARNING]
> **Pontos de atenção na v2:**
> - **Webhook A sem autenticação:** `Webhook ChangeDetection` (`alerta-zen`) está aberto (`authentication: none`), enquanto `Webhook Decisao Hermes` usa `headerAuth`.
> - **Certificado TLS:** `Baixar Pagina SEFAZ` e `Baixar Arquivo SEFAZ` usam `allowUnauthorizedCerts: true` devido à cadeia de certificados do portal SEFAZ.
> - **Tratamento de erro no Fluxo B:** Apenas `Remover Planilha Bruta` possui `onError: continueRegularOutput`; recomenda-se adicionar tratamento explícito para Drive/SMTP.
