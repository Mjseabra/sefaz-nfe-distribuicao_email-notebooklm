---
title: "Relatório Técnico — Pipeline SEFAZ NF-e (n8n + Google Drive + NotebookLM)"
date: 2026-11-14
tags:
  - n8n
  - sefaz
  - notebooklm
  - google-drive
  - telegram
  - mcp
  - automacao
status: em-producao
workflow_id: 2SvZmrqtG96GMlFS
---

# Relatório Técnico — Pipeline SEFAZ NF-e (n8n + Google Drive + NotebookLM)

> [!info] Visão Geral
> Automação de monitoramento de publicações fiscais da SEFAZ NF-e (`ChangeDetection.io` → `n8n` → `SMTP` / `Google Drive` / `NotebookLM` / `Telegram`), rodando na VPS `nx01` (`132.226.248.100`).
> - **Workflow n8n:** `SEFAZ NF-e – Monitoramento e Aprovação Manual` (`2SvZmrqtG96GMlFS`)
> - **Total de nós:** 75 (`httpRequest`: 34, `code`: 18, `if`: 10, `readWriteFile`: 3, `respondToWebhook`: 3, `webhook`: 2, `googleDrive`: 2, `emailSend`: 1, `telegram`: 1, `wait`: 1)
> - **Daemon auxiliar:** `notebooklm-sync.service` (`/home/ubuntu/scripts/notebooklm_receiver.py`, escutando em `172.19.0.1:8555` / `http://notebooklm_receiver:8555`)

---

## 1. Arquitetura do Fluxo

```mermaid
flowchart TD
    CD["Webhook do Changedetection (webhook-zen-01)"] --> TG1["Notificar Disparo Telegram"]
    CD --> SCRAPE["Obter Pagina → Extrair & Filtrar Catálogo"]
    SCRAPE --> IF_NEW{"Tem Novos Documentos?"}
    IF_NEW -- "Não" --> TG2["Notificar Triagem Sem Novidades"]
    IF_NEW -- "Sim" --> APPROVE["Fila / Aprovação Manual → Email SMTP"]
    APPROVE --> DRIVE["Upload Google Drive (RFB)"]
    DRIVE -- "Erro" --> DRIVE_ERR["Registrar Falha Ambigua → Notificar Falha Google Drive Telegram"]
    DRIVE -- "Sucesso" --> RESTORE["Restaurar IDs do Google Drive"]
    RESTORE --> AUTH_CHK["Verificar Auth NotebookLM"]
    AUTH_CHK --> IF_AUTH{"Cookies Autorizados?"}
    IF_AUTH -- "Sim" --> PREP["Preparar Itens para Sync NotebookLM"]
    PREP --> SYNC["Sync NotebookLM"]
    IF_AUTH -- "Não" --> BASE["Capturar Baseline cookies.txt → Inicializar Espera"]
    BASE --> TG_UNAUTH["Notificar Cookies Nao Autorizados Telegram"]
    TG_UNAUTH --> WAIT["Aguardar Atualizacao Cookies (60s)"]
    WAIT --> LOOP_CHK["Verificar Auth NotebookLM (Loop)"]
    LOOP_CHK --> IF_RET{"Auth Voltou?"}
    IF_RET -- "Sim" --> TG_OK["Notificar Cookies Atualizados Telegram"]
    IF_RET -- "Não" --> LIST_DRV["Listar cookies.txt no Drive (Loop)"]
    LIST_DRV --> EVAL_DRV["Avaliar Mudanca cookies.txt"]
    EVAL_DRV --> IF_CHG{"cookies.txt Atualizado?"}
    IF_CHG -- "Não" --> WAIT
    IF_CHG -- "Sim" --> DL_DRV["Baixar cookies.txt → Importar Cookies no NotebookLM"]
    DL_DRV --> IF_IMP{"Cookies Importados Validos?"}
    IF_IMP -- "Sim" --> TG_OK
    IF_IMP -- "Não" --> TG_BAD["Notificar Cookies Ainda Invalidos Telegram"] --> WAIT
    TG_OK --> PREP
```

---

## 2. Componentes e Endpoints Implementados

### 2.1 Alertas no Telegram (Observabilidade)
Todos os alertas usam `parse_mode: "HTML"` (evitando quebra de parsing com `_` em URLs e nomes de arquivos da SEFAZ):

| Nó | ID | Gatilho |
| :--- | :--- | :--- |
| `Notificar Disparo Telegram` | `nfe-notify-cd-trigger` | Disparo imediato do `Webhook do Changedetection` (ramo paralelo) |
| `Notificar Triagem Sem Novidades` | `nfe-notify-no-new-docs` | Ramo `false` de `Tem Novos Documentos?` (0 novos documentos no catálogo) |
| `Notificar Falha Google Drive Telegram` | `nfe-notify-drive-error` | Após `Registrar Falha Ambigua do Google Drive` (ramo de erro de `Upload Google Drive`) |
| `Notificar Cookies Nao Autorizados Telegram` | `nfe-notify-cookies-unauth` | Entrada no loop de espera quando `Cookies Autorizados?` = `false` |
| `Notificar Cookies Atualizados Telegram` | `nfe-notify-cookies-ok` | Retomada automática quando cookies são renovados/importados com sucesso |
| `Notificar Cookies Ainda Invalidos Telegram` | `nfe-notify-cookies-still-bad` | Quando `cookies.txt` mudou no Drive, mas a validação pós-importação falhou |

### 2.2 Gate de Autenticação & Auto-Retomada do NotebookLM
Para evitar erro fatal no `Sync NotebookLM` quando os cookies expiram:
1. **Probe de autenticação:** `Verificar Auth NotebookLM` chama `GET http://notebooklm_receiver:8555/api/notebooklm/auth-status` (que executa `notebooklm auth check --test --passive --json` no daemon).
2. **Espera sem erro:** Caso `auth_ok == false`, o fluxo captura o baseline (`modifiedTime` / `md5Checksum` / `version`) de `cookies.txt` na pasta `Cookies` do Google Drive (`1Qr_BEU_s0EyDN1MQe_1bD5J6HmdVo_Xd`), notifica via Telegram e entra em loop com `Aguardar Atualizacao Cookies` (60s).
3. **Detecção e importação automática:** Ao detectar alteração no `cookies.txt` (`1UmLqP2QDOZSt3DZtG-nSI0hS8aU6ebSd`), o fluxo baixa o arquivo do Drive e envia para `POST http://notebooklm_receiver:8555/api/notebooklm/import-cookies`. Se válido, notifica e segue para `Sync NotebookLM`.

### 2.3 Integração MCP do n8n
- **Endpoint:** `https://eric-adventure-compete-graphics.trycloudflare.com/mcp-server/http`
- **Configuração local:** `C:\Users\Marcelo\.gemini\config\mcp_config.json` (JWT HS256 com `aud: "mcp-server-api"` registrado em `user_api_keys` do SQLite do n8n).

---

## 3. Artefatos Gerados e Caminhos

- **Workflow sanitizado para compartilhamento/validação:**  
  `G:\Meu Drive\00 - Projetos\Antigravity_Projetos\n8n\001 - Nfe_NotebookLM\workflow_sefaz_nfe_notebooklm_sanitized.json`  
  *(Tokens do bot Telegram, `chat_id` e metadados de instância/dono removidos).*
- **Pasta monitorada no Google Drive (RFB):** `1GBUnMNiqua-jWjJ08CK8KcZjS-WoKYTB`
- **Pasta monitorada de Cookies:** `G:\Meu Drive\Gemini Notebook\RFB\Cookies` (`1Qr_BEU_s0EyDN1MQe_1bD5J6HmdVo_Xd`)

---

## 4. Pontos de Atenção / Próximos Passos

> [!warning] Autenticação NotebookLM Pendente
> Na última verificação de saúde (`GET /api/notebooklm/auth-status`), os cookies do NotebookLM estavam expirados (`auth_ok: false`). Assim que `cookies.txt` for atualizado em `G:\Meu Drive\Gemini Notebook\RFB\Cookies\cookies.txt`, o gate importará automaticamente e retomará o sync.

- [ ] Atualizar `G:\Meu Drive\Gemini Notebook\RFB\Cookies\cookies.txt` para reativar `auth_ok: true` no NotebookLM.
- [ ] Validar em execução real o ciclo completo do loop de espera + auto-importação de cookies.
- [ ] Se o amigo for **executar** (não apenas revisar) o JSON sanitizado, reconfigurar credenciais OAuth do Google Drive, SMTP, `httpHeaderAuth`, token/chat do Telegram e URL do `notebooklm_receiver`.
