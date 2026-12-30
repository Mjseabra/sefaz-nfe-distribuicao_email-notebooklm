# Relatório de Alterações no Pipeline SEFAZ NF-e

## Visão Geral
Este documento detalha as alterações implementadas no pipeline SEFAZ NF-e para corrigir vulnerabilidades, melhorar a resiliência e observabilidade, e garantir a conformidade com os requisitos técnicos e de segurança.

## Alterações Realizadas

### 1. **Remoção de Nós Órfãos e Legados**
- **Nós Removidos**:
  - `Notificar Telegram`
  - `Agrupar Anexos para E-mail`
  - `Converter para Google Sheets`
  - `Mover XLS para Arquivos`
  - `Processar Schemas ZIP`
  - `Registrar no Catálogo Local`
  - `E Planilha?`
  - `E Arquivo ZIP?`
- **Impacto**: Eliminação de componentes obsoletos e desconectados, simplificando a topologia do workflow.

### 2. **Normalização de Encoding UTF-8**
- **Nós Atualizados**:
  - `Extrair Itens da Página` (de `Extrair Itens da P├ígina`)
  - `Filtrar Novos pelo Catálogo` (de `Filtrar Novos pelo Cat├ílogo`)
- **Impacto**: Correção de problemas de encoding em nomes de nós e expressões dependentes.

### 3. **Resiliência de Scraping e Timeouts**
- **Nós Atualizados**:
  - `Obter Pagina`
  - `Baixar Arquivo`
- **Alterações**:
  - Adição de leitura polimórfica de `body.message` (aceita string JSON ou objeto parseado).
  - Configuração de `timeout: 30000`, `retryOnFail: true`, `maxTries: 2`, e `waitBetweenTries: 3000`.
- **Impacto**: Melhoria na robustez contra falhas de rede e timeouts durante o scraping.

### 4. **Restrição de Extensão e Parser de Data**
- **Nó Atualizado**: `Preparar Arquivo da Fila`
- **Alterações**:
  - Restrição de extensão exclusivamente para `.pdf`.
  - Suporte a datas nos formatos `DD/MM/YY` e `DD/MM/YYYY`.
- **Impacto**: Prevenção de arquivos inválidos na fila e normalização consistente de datas.

### 5. **Observabilidade de Enfileiramento**
- **Nó Adicionado**: `Notificar Lote Enfileirado Telegram`
- **Impacto**: Notificação ao operador via Telegram quando um lote é enfileirado com sucesso.

### 6. **Proteção Contra Concorrência no Fluxo B**
- **Nó Atualizado**: `Registrar Inicio do Email`
- **Alterações**:
  - Configuração de `onError: "stopWorkflow"` sem `continueOnFail`.
- **Impacto**: Garantia de que HTTP 409 Conflict aborta a execução imediatamente, evitando race conditions.

### 7. **Formatação e Alerta de Falha SMTP**
- **Nós Atualizados**:
  - `Agrupar PDFs Aprovados para E-mail` (adição de data de publicação)
  - `Enviar Email SMTP` (correção de encoding no subject)
  - `Registrar Falha Ambigua do E-mail` (conexão com novo nó de alerta)
- **Nó Adicionado**: `Notificar Falha Email Telegram`
- **Impacto**: Melhoria na formatação dos e-mails e alerta ao operador em caso de falha SMTP.

### 8. **Nomenclatura Legível no Google Drive**
- **Nó Atualizado**: `Upload Google Drive`
- **Alterações**:
  - Definição explícita do nome do arquivo usando o título do documento.
- **Impacto**: Arquivos no Google Drive com nomes legíveis e consistentes.

### 9. **Limite de Iterações e Tipagem no Loop de Cookies**
- **Nós Atualizados**:
  - `Notificar Cookies Nao Autorizados Telegram`
  - `Notificar Cookies Ainda Invalidos Telegram`
  - `Inicializar Espera de Cookies`
  - `Aguardar Atualizacao Cookies`
- **Nós Adicionados**:
  - `Incrementar Tentativa Cookies`
  - `Limite de Espera Atingido?`
  - `Preparar Falha Timeout Cookies`
- **Impacto**: Prevenção de loops infinitos e notificação ao operador após 60 tentativas falhas.

### 10. **Validação Estrita de Sucesso NotebookLM**
- **Nó Atualizado**: `Consolidar Resultado NotebookLM`
- **Alterações**:
  - Validação estrita de sucesso positivo (`status: "ok"` ou `ok: true` e `statusCode < 400`).
- **Nó Adicionado**: `Notificar Falha NotebookLM Telegram`
- **Impacto**: Garantia de que apenas respostas explícitas de sucesso são consideradas válidas.

### 11. **Reintegração de Documentos Superados**
- **Nó Reintegrado**: `Renomear Superados NotebookLM`
- **Nó Adicionado**: `Existem Superados a Renomear?`
- **Impacto**: Renomeação automática de versões superadas de documentos no NotebookLM.

### 12. **Validação E2E e Liberação para Produção**
- **Atualizações**:
  - Suíte de testes [test_n8n_workflow.py](tests/test_n8n_workflow.py) atualizada para refletir a nova topologia.
  - Restauração da lista oficial de destinatários no nó `Enviar Email SMTP`.
- **Impacto**: Garantia de conformidade e funcionamento correto em produção.

## Conclusão
Todas as alterações foram testadas e validadas, com o workflow publicado e ativo em produção. O pipeline agora atende aos requisitos de segurança, resiliência e observabilidade, garantindo operações confiáveis e auditáveis.

---

## Incidente e Correções de Produção (02/12/2026 – 04/12/2026)

### Contexto
Na execução `#45717` (`2026-12-02 19:40:28Z`) do workflow `SEFAZ NF-e – Monitoramento e Aprovação Manual` (`<WORKFLOW_ID>`), o webhook do Changedetection foi recebido e o alerta inicial foi enviado no Telegram, mas o lote não avançou para aprovação nem disparo de e-mail.

### 1. Erro de Certificado SSL no Portal SEFAZ (`Obter Pagina` e `Baixar Arquivo`)
- **Erro observado:** `unable to get local issuer certificate` (`SSL Issue: consider using the 'Ignore SSL issues' option`) no nó `Obter Pagina` (`node-obter-pagina`).
- **Correção aplicada:** habilitado `options.allowUnauthorizedCerts: true` nos nós `Obter Pagina` (`node-obter-pagina`) e `Baixar Arquivo` (`node-baixar-pdf`), com publicação da nova versão ativa (`activeVersionId: 219931fc-b845-4ae2-ab6c-cf693ecd0c8f`).
- **Validação:** reprocessamento na execução `#45795` concluído com `status: success`, criando o lote `07cbbd2ab58e4f7a91b37d7bea7a8281` (3 documentos).

### 2. Falha Silenciosa no Poller do Hermes (`nfe-gatekeeper-poll`)
- **Erro observado:** cron `nfe-gatekeeper-poll` no container `hermes-agent` falhando havia `8.276` execuções com `{"ok": false, "error": "Notification state file is unreadable"}`.
- **Causa raiz:** `/opt/data/state/nfe_gatekeeper_notifications.json` estava com proprietário `root:root` e permissão `0600`, impedindo leitura pelo usuário `hermes`.
- **Correção aplicada:** ajustada a posse do arquivo para `hermes:hermes` (`chown hermes:hermes /opt/data/state/nfe_gatekeeper_notifications.json`) e executado `/opt/data/scripts/nfe_queue_poller.sh` como `hermes`, atualizando `last_notified_batch_id` e enviando o prompt de aprovação no Telegram.

### 3. Aprovação sem Tool Call no Hermes e Reconciliação de Credenciais
- **Erro observado:** ao responder `aprovar` no Telegram (sessão `20261130_110358_5c0097f1`, msg `5830`), o agente respondeu confirmando a aprovação sem invocar `nfe_gatekeeper.py decide-message` (`tool_calls: None` no `state.db`).
- **Execução e falhas encadeadas no Fluxo B (`#45812`):**
  - `Enviar Email SMTP`: `succeeded` (3 PDFs enviados).
  - `Upload Google Drive`: falhou com `The credential "Google Drive account" needs to be reconnected.` (`<CREDENTIAL_ID>`), colocando o lote em `delivery_status: needs_reconciliation`.
  - `Sync NotebookLM`: bloqueado inicialmente por sessão expirada (`Authentication expired or invalid. Run 'notebooklm login' to re-authenticate.`).
- **Reconciliação concluída:**
  - Reconexão OAuth2 da credencial `Google Drive account` (`<CREDENTIAL_ID>` em `2026-12-02 20:30:54Z`), upload dos 3 PDFs para a pasta `<DRIVE_FOLDER_ID>` e registro de `google_drive: succeeded`.
  - Renovação e importação de `cookies.txt` via `/api/notebooklm/import-cookies` (`24` cookies, `modifiedTime: 2026-12-04T10:48:54.358Z`, `auth_ok: true`).
  - Sincronização das 3 fontes no caderno `<NOTEBOOK_ID>` (`<SOURCE_ID_1>`, `<SOURCE_ID_2>`, `<SOURCE_ID_3>`) e correção de encoding nos títulos via `notebooklm source rename` (decorrente de pipe sem `-Encoding UTF8` no PowerShell 5.1 durante o comando manual de reconciliação).
  - Lote `07cbbd2ab58e4f7a91b37d7bea7a8281` concluído com `status: complete`.

---

## Deploy e Correção de Autenticação NotebookLM (09/12/2026)

### 1. Atualizações no Daemon e Watchdog
- **`notebooklm_receiver.py`**:
  - Adicionado suporte ao papel `flux_b` nos endpoints `/api/notebooklm/auth-status` e `/api/notebooklm/import-cookies`.
  - Suporte a `cookies_txt` + persistência de `last_cookies_meta`, timeouts configuráveis e correção na leitura do body no `do_POST`.
  - Retorno HTTP `200` com `auth_ok`, `expires_at`, `ttl_seconds`, `last_checked`, `last_cookies_meta` e `error` na raiz do JSON.
  - Corrigida a sintaxe do CLI `notebooklm` v0.8.5: flag `--profile <X>` movida para antes do subcomando `auth` (`notebooklm --profile <X> auth ...`) e removido `-n NOTEBOOK_ID` inválido de `auth import-cookies`.
- **`ops/nfe_notebooklm_watchdog.py`**:
  - Renovação proativa (`TTL < 12h`), alerta antecipado no Telegram (`TTL < 24h`), rotação por `NOTEBOOKLM_PROFILES` e `reconcile()` automático quando a sessão está válida.
  - `last_renewed_at` atualizado apenas após renovação real.
  - Corrigida a chamada `cli_auth_refresh` para `notebooklm --profile <X> auth refresh --verify` (sem `-n NOTEBOOK_ID`).
- **Testes unitários**: `python -m unittest discover -s tests` → **57 testes passando (`OK`)**.

### 2. Deploy e Validação na VPS (`<VPS_HOST>`)
- **Backups (`20261209-101840`)**: `notebooklm_receiver.py.bak-20261209-101840`, `nfe_notebooklm_watchdog.py.bak-20261209-101840`, `/etc/notebooklm-sync.env.bak-20261209-101840`.
- **Ambiente (`/etc/notebooklm-sync.env`)**: garantidas as variáveis `NOTEBOOKLM_PROFILES=default,secondary`, `NOTEBOOKLM_EARLY_WARNING_TTL=86400`, `NOTEBOOKLM_RENEW_TTL_THRESHOLD=43200` e `TELEGRAM_TARGET`.
- **Perfis de sessão**:
  - `default`: importados `23` cookies para `/home/ubuntu/.notebooklm/profiles/default/storage_state.json`; `GET /api/notebooklm/auth-status` validado com **HTTP `200`** (`auth_ok: true`, `checked_by: "flux_b"`).
  - `secondary`: importados `25` cookies de segunda conta Google (Editor no Google Drive e no NotebookLM) para `/home/ubuntu/.notebooklm/profiles/secondary/storage_state.json`; `auth check --test --passive --json` retornou `status: "ok"` (`token_fetch: true`) e `source list` listou `231` fontes.
- **Serviços systemd**: `notebooklm-sync.service` (`<DAEMON_HOST>:8555`), `nfe-notebooklm-watchdog.timer` ativos e `nfe-notebooklm-watchdog.service` finalizado com `exit 0`.
