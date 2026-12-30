# Prompt de Deploy — Correção de Expiração de Cookies do NotebookLM (Solução A+C+D)

## Contexto

Os cookies do NotebookLM expiram periodicamente, deixando lotes retidos em `needs_reconciliation` (email e Drive já concluídos, falta apenas o vínculo no NotebookLM). A estratégia vigente é reativa: só age **depois** de expirar (`auth_ok: false`), com um loop limitado de 60 tentativas (~60 min) e renovação dependente de intervenção manual.

Esta solução combina três abordagens:

* **A — Renovação proativa agendada**: verificar TTL da sessão e renovar **antes** do vencimento, com alerta antecipado no Telegram.
* **C — Sessão persistente / múltiplos perfis**: rotacionar perfis (`storage_state`) para fallback quando um é invalidado.
* **D — Reprocessamento automático de lotes retidos**: o watchdog reconcilia lotes em `needs_reconciliation` sempre que a sessão estiver válida, não apenas na transição `False → True`.

---

## Escopo do que DEVE ser alterado

### 1. Daemon Python (`notebooklm_receiver.py`) — na VPS

Três endpoints de autenticação alinhados ao contrato do workflow n8n (`<WORKFLOW_ID>`):

| Endpoint | Método | Papéis | Descrição |
|---|---|---|---|
| `/api/notebooklm/auth-status` | GET | `flux_b`, `operator` | Executa `notebooklm auth check --test --passive --json` e retorna HTTP `200` com `auth_ok`, `expires_at`, `ttl_seconds`, `last_checked`, `last_cookies_meta` e `error` na raiz do JSON (além do objeto `auth`). |
| `/api/notebooklm/auth-refresh` | POST | `operator` | Executa `notebooklm auth refresh [--profile <X>] --verify`. Aceita `profile` opcional no body JSON. |
| `/api/notebooklm/import-cookies` | POST | `flux_b`, `operator` | Aceita `cookies_txt` (+ `modifiedTime`, `md5Checksum` enviados pelo n8n) **ou** `cookies_path` local, importa via `notebooklm auth import-cookies [--profile <X>] <path> -n <NOTEBOOK_ID>`, persiste `last_cookies_meta` e retorna HTTP `200` com `auth_ok` na raiz. |

Variáveis de ambiente a garantir:
* `NOTEBOOKLM_PROFILES` (padrão: `default,secondary`)
* `NOTEBOOKLM_CLI` apontando para o CLI do NotebookLM instalado (padrão: `/home/ubuntu/.venvs/notebooklm/bin/notebooklm`)
* `NOTEBOOKLM_AUTH_CHECK_TIMEOUT` (padrão: `30`), `NOTEBOOKLM_AUTH_REFRESH_TIMEOUT` (padrão: `120`), `NOTEBOOKLM_IMPORT_COOKIES_TIMEOUT` (padrão: `60`)

### 2. Watchdog (`ops/nfe_notebooklm_watchdog.py`) — na VPS

Substituir a lógica atual por:

* Consultar o CLI diretamente (`notebooklm auth check --test --passive --json`) a cada execução do timer.
* Se `ttl_seconds < 24h` (configurável via `NOTEBOOKLM_EARLY_WARNING_TTL`), enviar alerta antecipado no Telegram.
* Se `ttl_seconds < 12h` (configurável via `NOTEBOOKLM_RENEW_TTL_THRESHOLD`) **ou** sessão inválida, tentar renovar automaticamente rotacionando pelos perfis definidos em `NOTEBOOKLM_PROFILES`.
* Se a sessão estiver válida, executar `reconcile()` para concluir lotes retidos automaticamente (linkar PDFs ao caderno via `source add-drive` e marcar `notebooklm` como `succeeded`).
* Manter envio de Telegram apenas em caso de falha real, alerta antecipado ou restabelecimento.

### 3. Variáveis de ambiente — `/etc/notebooklm-sync.env` — na VPS

Adicionar/confirmar (verificando antes para evitar duplicação e garantindo `TELEGRAM_TARGET` real):

```env
NOTEBOOKLM_PROFILES=default,secondary
NOTEBOOKLM_EARLY_WARNING_TTL=86400
NOTEBOOKLM_RENEW_TTL_THRESHOLD=43200
TELEGRAM_TARGET=telegram:<CHAT_ID_AUTORIZADO>
```

### 4. Perfil secundário — na VPS

Garantir que exista um perfil de sessão válido para fallback:

```bash
~/.notebooklm/profiles/secondary/storage_state.json
```

Este perfil deve ter sido autenticado anteriormente (`notebooklm login --profile secondary`).

---

## O que NÃO deve ser alterado no n8n (conforme Constituição do projeto)

* **Não criar webhooks públicos do Telegram.** Todas as decisões de aprovação usam Long Polling de saída (Hermes).
* **Não expor novas portas externas.** A porta 8555 do daemon continua restrita à rede interna `rede-automacao`.
* **Não alterar a lista de destinatários configurada no nó `Enviar Email SMTP` do Fluxo B** (atualmente com destinatários de produção) sem autorização explícita.
* **Não gravar estado de negócio, fila ou regras no SQLite do n8n.** A fila permanece gerenciada pelo daemon Python em `fila_pendencias.json`.
* **Não adicionar nós que violem a ordem de entrega** `email → google_drive → notebooklm` imposta pelo daemon.

---

## Passos de execução na VPS (via `ssh <VPS_HOST>`)

> Execute estes comandos **você mesmo** no terminal local. Não envie senhas ou tokens neste chat.

### 1. Backup dos arquivos atuais

```bash
ssh <VPS_HOST> "sudo cp /home/ubuntu/scripts/notebooklm_receiver.py /home/ubuntu/scripts/notebooklm_receiver.py.bak-$(date +%Y%m%d-%H%M%S)"
ssh <VPS_HOST> "sudo cp /home/ubuntu/scripts/nfe_notebooklm_watchdog.py /home/ubuntu/scripts/nfe_notebooklm_watchdog.py.bak-$(date +%Y%m%d-%H%M%S)"
ssh <VPS_HOST> "sudo cp /etc/notebooklm-sync.env /etc/notebooklm-sync.env.bak-$(date +%Y%m%d-%H%M%S)"
```

### 2. Copiar os arquivos atualizados para a VPS

A partir do seu terminal local (PowerShell), na pasta do projeto:

```powershell
scp notebooklm_receiver.py <VPS_HOST>:/tmp/notebooklm_receiver.py.new
scp ops/nfe_notebooklm_watchdog.py <VPS_HOST>:/tmp/nfe_notebooklm_watchdog.py.new
```

### 3. Aplicar na VPS

```bash
ssh <VPS_HOST> <<'EOF'
sudo mv /tmp/notebooklm_receiver.py.new /home/ubuntu/scripts/notebooklm_receiver.py
sudo chown ubuntu:ubuntu /home/ubuntu/scripts/notebooklm_receiver.py
sudo chmod 755 /home/ubuntu/scripts/notebooklm_receiver.py

sudo mv /tmp/nfe_notebooklm_watchdog.py.new /home/ubuntu/scripts/nfe_notebooklm_watchdog.py
sudo chown ubuntu:ubuntu /home/ubuntu/scripts/nfe_notebooklm_watchdog.py
sudo chmod 755 /home/ubuntu/scripts/nfe_notebooklm_watchdog.py
EOF
```

### 4. Atualizar variáveis de ambiente (idempotente)

```bash
ssh <VPS_HOST> <<'EOF'
grep -q '^NOTEBOOKLM_PROFILES=' /etc/notebooklm-sync.env || echo 'NOTEBOOKLM_PROFILES=default,secondary' | sudo tee -a /etc/notebooklm-sync.env >/dev/null
grep -q '^NOTEBOOKLM_EARLY_WARNING_TTL=' /etc/notebooklm-sync.env || echo 'NOTEBOOKLM_EARLY_WARNING_TTL=86400' | sudo tee -a /etc/notebooklm-sync.env >/dev/null
grep -q '^NOTEBOOKLM_RENEW_TTL_THRESHOLD=' /etc/notebooklm-sync.env || echo 'NOTEBOOKLM_RENEW_TTL_THRESHOLD=43200' | sudo tee -a /etc/notebooklm-sync.env >/dev/null
grep -q '^TELEGRAM_TARGET=' /etc/notebooklm-sync.env || echo 'TELEGRAM_TARGET=telegram:<CHAT_ID_AUTORIZADO>' | sudo tee -a /etc/notebooklm-sync.env >/dev/null
EOF
```

### 5. Reiniciar serviços

```bash
ssh <VPS_HOST> "sudo systemctl restart notebooklm-sync.service"
ssh <VPS_HOST> "sudo systemctl restart nfe-notebooklm-watchdog.timer"
ssh <VPS_HOST> "sudo systemctl restart nfe-notebooklm-watchdog.service"
```

### 6. Validar endpoints do daemon

```bash
# Carrega o token diretamente na VPS sem expor segredos no terminal local
ssh <VPS_HOST> 'bash -lc "set -a; source /etc/notebooklm-sync.env; set +a; curl -s -H \"Authorization: Bearer \$QUEUE_FLOW_B_TOKEN\" http://<DAEMON_HOST>:8555/api/notebooklm/auth-status"'
```

Esperado: HTTP `200` com JSON contendo `auth_ok`, `ttl_seconds`, `expires_at` e `last_cookies_meta` na raiz, sem erro HTML genérico.

---

## Passos no n8n (via MCP ou UI — workflow `<WORKFLOW_ID>`)

Verificações e ajustes opcionais no workflow *SEFAZ NF-e – Monitoramento e Aprovação Manual*:

1. **Loop de cookies (opcional):** o nó `Aguardar Atualizacao Cookies` está em `60s` e `Limite de Espera Atingido?` em `60` tentativas (total 60 min). Se reduzir para `30s` mantendo `60` tentativas, o timeout cai para 30 min; para preservar 60 min com intervalo de `30s`, ajuste o limite para `120` tentativas.
2. **Endpoints e credencial:** confirmar que `Verificar Auth NotebookLM` e `Verificar Auth NotebookLM (Loop)` chamam `GET http://notebooklm_receiver:8555/api/notebooklm/auth-status`, e `Importar Cookies no NotebookLM` chama `POST http://notebooklm_receiver:8555/api/notebooklm/import-cookies`, ambos com a credencial **`NFE Daemon Flow B`** (`id: <CREDENTIAL_ID>`).
3. **Notificações Telegram:** as **decisões de aprovação** continuam 100% via Hermes/Long Polling. *(Observação: existem atualmente 9 nós de alerta operacional no workflow enviando diretamente via Bot API para `chat_id: <CHAT_ID_AUTORIZADO>`; não alterá-los neste deploy, mas planejar migração do token hardcoded para credencial/env).*
4. **Webhook do Fluxo B:** validar que o nó `Webhook do Fluxo B` (`POST /webhook/nfe-aprovado-interno`) continua protegido por Header Auth com a credencial **`NFE Hermes Webhook`** (`id: <CREDENTIAL_ID>`).
5. **Pendência conhecida (`Preparar Falha Timeout Cookies`):** este nó envia `failure.items: []`, o que é rejeitado com HTTP `422` pelo daemon caso o timeout de 60 tentativas seja atingido; corrigir em manutenção futura preenchendo `failure.items` com os documentos do lote.

---

## Checklist de validação após deploy

| Item | Como verificar |
|---|---|
| Endpoint `auth-status` responde JSON estruturado | `curl` com token `flux_b` e `operator` → HTTP `200` com `auth_ok` na raiz |
| Endpoint `import-cookies` aceita `cookies_txt` | `POST` simulado com `cookies_txt` retorna HTTP `200` com `auth_ok` e atualiza `last_cookies_meta` |
| Renovação proativa funciona | Quando TTL < 12h, watchdog executa `auth refresh` sem falha |
| Perfil secundário disponível | `notebooklm auth check --profile secondary --json` retorna `auth_ok: true` |
| Lotes retidos são reconciliados | Lotes em `needs_reconciliation` voltam a `complete` após sessão válida |
| Nenhuma nova porta exposta | `ss -tlnp` na VPS mostra apenas as portas existentes |
| Telegram recebe alerta antecipado | Quando TTL < 24h, mensagem no chat autorizado |
| Testes da suíte passam | `python -m unittest discover -s tests` na pasta do projeto |

---

## Arquivos modificados (referência)

* `notebooklm_receiver.py` — endpoints de auth compatíveis com n8n (`flux_b`/`operator`, `auth_ok` na raiz, suporte a `cookies_txt` + `last_cookies_meta`, timeouts e correção de leitura do body no `do_POST`)
* `ops/nfe_notebooklm_watchdog.py` — renovação proativa, múltiplos perfis, reconcile automático e atualização de `last_renewed_at` apenas após renovação real
* `/etc/notebooklm-sync.env` — variáveis de ambiente (na VPS)

---

⚠️ **Segurança**: Não compartilhe tokens, senhas, chaves privadas ou `cookies.txt` neste chat. Todos os segredos devem ser injetados via `/etc/notebooklm-sync.env` ou mecanismo de secrets do n8n, nunca versionados no repositório.
