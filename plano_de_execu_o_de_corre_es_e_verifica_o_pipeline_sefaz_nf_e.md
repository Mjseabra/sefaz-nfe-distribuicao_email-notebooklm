# Plano de Execução Incremental de Correções e Testes de Verificação
**Projeto**: Pipeline SEFAZ NF-e (`n8n` v1+ / `notebooklm_receiver:8555`)  
**Estratégia**: 1 Correção Atômica por Vez + 1 Teste de Verificação Imediato (Gate de Qualidade)  
**Regra de Segurança Pré-Execução**: Antes de iniciar o Passo 1, exporte um backup integral do workflow atual (`workflow_backup_pre_fix.json`), faça backup de `fila_pendencias.json` e `notebooklm_catalog.json`, e fixe `toEmail` do nó `Enviar Email SMTP` exclusivamente em `operador@exemplo.com.br` (`ccEmail` e `bccEmail` vazios) até o encerramento completo da validação.

---

## Passo 1 — Remoção de Nós Órfãos / Desconectados (Limpeza de Topologia)

### 1.1 Correção a Aplicar
Remover do canvas do n8n os nós legados que não possuem arestas de entrada ou saída (`Notificar Telegram`, `Agrupar Anexos para E-mail`, `Converter para Google Sheets`, `Mover XLS para Arquivos`, `Processar Schemas ZIP`, `Registrar no Catálogo Local`, `E Planilha?`, `E Arquivo ZIP?`).  
*(Nota: O nó `Renomear Superados NotebookLM` será tratado especificamente no Passo 11).*

### 1.2 Teste de Verificação (Gate 1)
- **Ação**: Exportar o JSON do workflow atualizado no n8n e validar a conectividade do grafo (via UI ou script Python).
- **Critério de Aprovação**:
  1. Nenhum dos 8 nós obsoletos listados existe no array `nodes[]`.
  2. Todos os nós restantes (exceto gatilhos `Webhook do Changedetection` e `Webhook do Fluxo B`) possuem pelo menos 1 conexão de entrada válida em `connections`.
  3. O botão **Save** do n8n salva o workflow sem alertas de referência quebrada.

---

## Passo 2 — Normalização de Encoding UTF-8 nos Nomes dos Nós e Expressões Dependentes

### 2.1 Correção a Aplicar
1. Renomear na UI do n8n:
   - `Extrair Itens da P├ígina` → `Extrair Itens da Página`
   - `Filtrar Novos pelo Cat├ílogo` → `Filtrar Novos pelo Catálogo`
2. Atualizar o nó `Preparar Documentos Aprovados` (`Code`):
   ```javascript
   const filterResult = $input.first().json;
   const context = $('Extrair Itens da Página').first().json;
   ```
3. Atualizar o parâmetro `jsonBody` do nó `Notificar Triagem Sem Novidades` (removendo o `try/catch` silencioso):
   ```javascript
   ={{ (() => {
     const esc = s => String(s || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
     const ctx = $('Extrair Itens da Página').first().json;
     const title = esc(ctx.portalTitle || "Portal SEFAZ");
     const url = esc(ctx.portalUrl || "URL não informada");
     const total = ctx.totalExtracted ?? 0;
     const text = "ℹ️ <b>SEFAZ Monitor — Triagem Concluída</b>\n\n" +
       "<b>Origem:</b> " + title + "\n" +
       "<b>URL:</b> " + url + "\n" +
       "<b>Itens na página:</b> " + total + "\n" +
       "<b>Novos documentos:</b> 0\n" +
       "<b>Resultado:</b> Nenhuma novidade detectada (itens já catalogados ou fora da janela).";
     return JSON.stringify({ chat_id: "<TELEGRAM_CHAT_ID>", parse_mode: "HTML", disable_web_page_preview: true, text });
   })() }}
   ```

### 2.2 Teste de Verificação (Gate 2)
- **Ação**: Disparar `POST /webhook/alerta-zen` com uma URL de página da SEFAZ cujos documentos já estejam catalogados (cenário de 0 novidades).
- **Critério de Aprovação**:
  1. O fluxo segue pelo ramo `false` de `Tem Novos Documentos?`.
  2. O alerta recebido no Telegram exibe o título real da página (`Origem: Nfe - Notas Técnicas` ou equivalente, nunca `Portal SEFAZ` genérico) e `Itens na página: N` com $N > 0$.

---

## Passo 3 — Resiliência de Scraping, Timeouts e Leitura Polimórfica no Fluxo A

### 3.1 Correção a Aplicar
1. No nó `Obter Pagina` (`httpRequest`), atualizar o parâmetro `url` para aceitar `body.message` tanto como string JSON quanto como objeto já parseado:
   ```javascript
   ={{ (() => { const m = $('Webhook do Changedetection').first().json.body.message; return (typeof m === 'string' ? JSON.parse(m) : m).url; })() }}
   ```
2. Nos nós `Obter Pagina` e `Baixar Arquivo`, configurar em **Options → Timeout**: `30000` (30 segundos) e ativar **Settings → Retry On Fail** (`Max Tries: 2`, `Wait Between Tries: 3000` ms).

### 3.2 Teste de Verificação (Gate 3)
- **Ação**: Enviar dois disparos de teste para `POST /webhook/alerta-zen`:
  1. Payload com `message` serializado como string JSON.
  2. Payload com `message` enviado como objeto JSON nativo (`"message": { "url": "..." }`).
- **Critério de Aprovação**:
  1. Ambos os disparos executam `Obter Pagina` com status HTTP 200 sem erro de `JSON.parse`.
  2. Na aba **Settings** de ambos os nós, `timeout: 30000` e `retryOnFail: true` estão persistidos.

---

## Passo 4 — Restrição de Extensão e Parser de Data (2 e 4 Dígitos) em `Preparar Arquivo da Fila`

### 4.1 Correção a Aplicar
No nó `Preparar Arquivo da Fila` (`Code`), restringir a extensão aceita exclusivamente a `.pdf` (alinhado com o contrato do daemon e do Fluxo B) e adicionar suporte a datas no formato `DD/MM/YY` além de `DD/MM/YYYY`:
```javascript
const extMatch = fileName.match(/\.(pdf)$/i);
if (!extMatch) {
  throw new Error(`Unsupported file extension for file: ${fileName}. Only .pdf is allowed.`);
}
```
E no regex de extração de data:
```javascript
const brDateMatch = dateSource.match(/\b(\d{2})\/(\d{2})\/(\d{2,4})\b/);
if (brDateMatch) {
  const year = brDateMatch[3].length === 2 ? `20${brDateMatch[3]}` : brDateMatch[3];
  isoDate = `${year}-${brDateMatch[2]}-${brDateMatch[1]}`;
}
```

### 4.2 Teste de Verificação (Gate 4)
- **Ação**: Executar o Fluxo A com um documento de teste cuja descrição contenha data abreviada (`14/11/26`) e validar que o arquivo seja enfileirado; em seguida, testar unitariamente o nó `Preparar Arquivo da Fila` com `fileName: "schema.zip"`.
- **Critério de Aprovação**:
  1. A data `14/11/26` é normalizada para `2026-11-14` e aceita pelo `POST /api/queue/add`.
  2. Um arquivo `.zip` é rejeitado explicitamente antes de contaminar a fila com `mime_type: "pdf"`.

---

## Passo 5 — Observabilidade de Enfileiramento no Final do Fluxo A

### 5.1 Correção a Aplicar
Adicionar um nó `httpRequest` chamado `Notificar Lote Enfileirado Telegram` conectado após `Confirmar Lote para Hermes`, com `onError: "continueRegularOutput"`, enviando resumo do `batch_id` e `added` ao chat autorizado quando `$json.status === 'pending'`.

### 5.2 Teste de Verificação (Gate 5)
- **Ação**: Disparar o Fluxo A com 1 documento novo elegível (ausente do catálogo).
- **Critério de Aprovação**:
  1. O lote é criado em `fila_pendencias.json` sob `pending[]`.
  2. O operador recebe no Telegram a confirmação de que o `batch_id` foi enfileirado com sucesso e aguarda aprovação via Hermes.

---

## Passo 6 — Proteção Contra Concorrência (Race Condition) no Fluxo B

### 6.1 Correção a Aplicar
Garantir que o nó `Registrar Inicio do Email` (`POST /api/queue/resolve` com `step: "email", outcome: "started"`) esteja configurado com `onError: "stopWorkflow"` (padrão) e sem `continueOnFail`, assegurando que qualquer resposta HTTP `409 Conflict` do daemon aborte imediatamente a execução antes da leitura de binários ou disparo SMTP.

### 6.2 Teste de Verificação (Gate 6)
- **Ação**: Aprovar um lote de teste no daemon e disparar **duas requisições simultâneas** (paralelas, `< 50ms` de diferença) para `POST /webhook/nfe-aprovado-interno` com o mesmo `batch_id`.
- **Critério de Aprovação**:
  1. Apenas **1 execução** prossegue até `Enviar Email SMTP`.
  2. A segunda execução falha fechado em `Registrar Inicio do Email` (HTTP 409 do lock atômico do daemon) e **apenas 1 e-mail** é entregue na caixa de entrada.

---

## Passo 7 — Formatação UTF-8, Data de Publicação no E-mail e Alerta de Falha SMTP

### 7.1 Correção a Aplicar
1. No nó `Agrupar PDFs Aprovados para E-mail` (`Code`), utilizar a função `fmt(i.date)` na montagem da lista HTML:
   ```javascript
   const rows = documents.map(i => '<li style="margin:0 0 8px 0;"><b>[NOVO]</b> ' + esc(i.title) + ' <span style="color:#64748b;font-size:12px;">(' + fmt(i.date) + ')</span></li>').join('');
   ```
2. No nó `Enviar Email SMTP`, corrigir o encoding do parâmetro `subject`:
   ```text
   =🔔 Atualização Fiscal ({{ $json.totalDocs }} arquivo(s))
   ```
3. Conectar a saída de `Registrar Falha Ambigua do E-mail` a um novo nó `Notificar Falha Email Telegram` (`httpRequest`, `onError: "continueRegularOutput"`), alertando o operador caso o envio SMTP falhe.

### 7.2 Teste de Verificação (Gate 7)
- **Ação**:
  1. Executar o Fluxo B com um lote válido e inspecionar o e-mail recebido em `operador@exemplo.com.br`.
  2. Simular falha temporária na credencial SMTP (ex: porta incorreta) e executar com um lote de teste.
- **Critério de Aprovação**:
  1. O assunto do e-mail exibe o emoji `🔔` sem caracteres corrompidos e o corpo HTML exibe `(DD/MM/YYYY)` ao lado de cada título.
  2. Na falha simulada do SMTP, o daemon registra `step: "email", outcome: "uncertain"` e o operador recebe o alerta de falha no Telegram.

---

## Passo 8 — Nomenclatura Legível dos Arquivos no Google Drive

### 8.1 Correção a Aplicar
No nó `Upload Google Drive` (`node-google-drive-upload`), definir explicitamente o parâmetro `name`:
```javascript
={{ ($('Preparar Documentos para Google Drive').item.json.title || 'Documento_SEFAZ').replace(/[\\/:*?"<>|]+/g, ' ').trim() + '.pdf' }}
```

### 8.2 Teste de Verificação (Gate 8)
- **Ação**: Executar o Fluxo B até a conclusão do upload no Google Drive para um documento cujo título contenha acentos e espaços (ex: `Nota Técnica 2026.001 - v.1.00`).
- **Critério de Aprovação**:
  1. O arquivo aparece na pasta RFB do Google Drive com o nome legível `Nota Técnica 2026.001 - v.1.00.pdf` (e não `<document_id>.pdf`).
  2. O nó `Restaurar IDs do Google Drive` preserva corretamente o `drive_file_id` e o `document_id` originais para a etapa do NotebookLM.

---

## Passo 9 — Limite Máximo de Iterações e Correção de Tipagem no Loop de Cookies

### 9.1 Correção a Aplicar
1. Nos nós `Notificar Cookies Nao Autorizados Telegram` e `Notificar Cookies Ainda Invalidos Telegram`, substituir `.slice(0, 200)` por coerção segura de objeto/string:
   ```javascript
   const rawErr = $("Verificar Auth NotebookLM").first().json.error;
   const errStr = typeof rawErr === "object" && rawErr !== null ? (rawErr.message || JSON.stringify(rawErr)) : String(rawErr || "Cookies expirados");
   const err = esc(errStr.slice(0, 200));
   ```
2. No nó `Inicializar Espera de Cookies` (`Code`), adicionar contador `attempt: 1` e incrementar `attempt: Number($json.attempt || 0) + 1` a cada volta do loop.
3. Adicionar um nó `IF` (`Limite de Espera Atingido?`: `$json.attempt >= 60`) antes de `Aguardar Atualizacao Cookies`:
   - Se `true` (60 minutos decorridos), rotear para `Registrar Falha Ambigua do NotebookLM` (que entregará o lote ao `nfe_notebooklm_watchdog.py` para auto-cura assíncrona).
   - Se `false`, prosseguir para `Aguardar Atualizacao Cookies` (60s).

### 9.2 Teste de Verificação (Gate 9)
- **Ação**:
  1. Simular resposta `{ "auth_ok": false, "error": { "code": "EXPIRED", "message": "Token inválido" } }` em `Verificar Auth NotebookLM`.
  2. Testar o nó `Limite de Espera Atingido?` com `attempt: 60` (pode-se reduzir temporariamente o Timer de 60s para 2s durante o teste).
- **Critério de Aprovação**:
  1. O alerta Telegram é enviado sem `TypeError: (...).slice is not a function`, exibindo `Token inválido`.
  2. Ao atingir o limite de tentativas, o loop encerra limpo e registra `step: "notebooklm", outcome: "uncertain"` no daemon sem travar a execução do n8n.

---

## Passo 10 — Validação Estrita de Sucesso e Alerta de Falha no Sync NotebookLM

### 10.1 Correção a Aplicar
1. No nó `Consolidar Resultado NotebookLM` (`Code`), substituir a detecção permissiva de falha por validação estrita de sucesso positivo:
   ```javascript
   const isExplicitSuccess = !raw.error && (body.status === 'ok' || body.ok === true) && Number(raw.statusCode || body.statusCode || 200) < 400;
   const isFailure = !isExplicitSuccess;
   ```
2. Conectar a saída de `Registrar Falha Ambigua do NotebookLM` a um novo nó `Notificar Falha NotebookLM Telegram` (`httpRequest`, `onError: "continueRegularOutput"`), listando o `batch_id`, os títulos dos documentos que falharam e o erro retornado pelo daemon.

### 10.2 Teste de Verificação (Gate 10)
- **Ação**: Simular retorno `{}` (payload vazio sem `status: "ok"`) ou HTTP 500 em `POST /api/sync-notebooklm` após upload bem-sucedido no Google Drive.
- **Critério de Aprovação**:
  1. `Consolidar Resultado NotebookLM` classifica o resultado como falha (`failedCount > 0`).
  2. O daemon marca o lote como `needs_reconciliation` preservando os `drive_file_id` já criados.
  3. O operador recebe a notificação detalhada no Telegram e `Concluir Lote Aprovado` **não** é chamado.

---

## Passo 11 — Reintegração da Marcação de Documentos Superados (`Renomear Superados NotebookLM`)

### 11.1 Correção a Aplicar
Conectar o nó `Renomear Superados NotebookLM` (`POST /api/rename-superseded`) após `Concluir Lote Aprovado` (precedido de um nó `IF` verificando se existem títulos removidos/superados associados ao lote), garantindo que versões anteriores sejam prefixadas com `[Z -Duplicadas Red] ` no NotebookLM.

### 11.2 Teste de Verificação (Gate 11)
- **Ação**: Executar um fluxo completo onde o diff do portal indique substituição de versão anterior (ou acionar o ramo com lista de superados preenchida).
- **Critério de Aprovação**:
  1. O endpoint `POST /api/rename-superseded` é chamado com `old_titles` e `prefix: "[Z -Duplicadas Red] "`.
  2. O lote é finalizado com `status: "completed"`.

---

## Passo 12 — Validação End-to-End (E2E) e Liberação para Produção

### 12.1 Correção a Aplicar
1. Atualizar a suíte automatizada `tests/test_n8n_workflow.py` para refletir a nova topologia (zero nós órfãos, validação dos nós de loop de cookies e alertas Telegram).
2. Restaurar a lista oficial de destinatários no parâmetro `toEmail` do nó `Enviar Email SMTP`.

### 12.2 Teste de Verificação Final (Gate 12 — Go-Live)
- **Ação**:
  1. Rodar `pytest tests/test_n8n_workflow.py` no servidor.
  2. Executar 1 ciclo completo de ponta a ponta (Coleta Fluxo A → Aprovação via Telegram no Hermes → Distribuição Fluxo B → Verificação no E-mail, Google Drive e NotebookLM).
- **Critério de Aprovação**:
  1. 100% dos testes unitários e de contrato passam (`PASSED`).
  2. O ciclo E2E conclui sem erros, remove o lote de `approved[]` em `fila_pendencias.json` e grava os documentos em `notebooklm_catalog.json`.