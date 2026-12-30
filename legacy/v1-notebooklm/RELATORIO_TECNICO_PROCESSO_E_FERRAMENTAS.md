# Relatório Técnico: SEFAZ NF-e – Monitoramento, Aprovação Manual e Distribuição Inteligente

**Repositório:** `Mjseabra/sefaz-nfe-distribuicao_email-notebooklm`  
**Data:** 04/11/2026  
**Autor:** Antigravity AI Assistant  
**Status da Solução:** Produção / Documentado  

---

## 1. Visão Geral da Solução

O projeto implementa uma arquitetura orientada a eventos, desacoplada, resiliente e auditável para:
1. **Monitorar** continuamente os Informes Técnicos e Notas Técnicas publicados no Portal Nacional da SEFAZ NF-e.
2. **Triar com Aprovação Humana Obrigatória (Human-in-the-Loop)** via bot interativo no Telegram, garantindo que nenhum documento seja processado ou disparado sem consentimento explícito.
3. **Distribuir** alertas aos destinatários corporativos via e-mail transacional (SMTP) com templates padronizados em HTML e PDFs oficiais anexados.
4. **Armazenar em Nuvem** com sincronização estruturada no Google Drive.
5. **Indexar no Google NotebookLM** como fonte dinâmica de consulta, viabilizando pesquisas contextuais e assistidas por IA sobre a legislação tributária da NF-e.

---

## 2. Diagrama de Arquitetura e Fluxo de Dados

```mermaid
flowchart TD
    A["Portal Nacional SEFAZ NF-e"] -->|1. Varredura periódica CSS (#conteudoDinamico)| B["Changedetection.io"]
    B -->|2. Webhook JSON (/webhook/alerta-zen)| C["n8n Workflow (Ingestão)"]
    C -->|3. Download de PDFs & Extração de Metadados| D["Cache Local / Shared Volume"]
    C -->|4. Enfileiramento REST: POST /api/queue/add| E["Daemon Python (notebooklm_receiver.py)"]
    E -->|5. Long Polling & Enfileiramento Atômico| F["Hermes Gatekeeper (Telegram)"]
    F -->|6. Notificação Interativa ao Operador| G{"Decisão no Telegram"}
    
    G -->|Rejeitado| H["Registra no Catálogo & Encerra Lote"]
    G -->|Aprovado| I["Callback n8n com Header Auth"]
    
    I --> J["1. Disparo de E-mail SMTP (HTML + PDFs anexos)"]
    I --> K["2. Upload para o Google Drive"]
    I --> L["3. Indexação como Fonte no Google NotebookLM"]
```

---

## 3. Matriz de Componentes e Tecnologias

| Componente | Tecnologia | Caminho no Repositório | Responsabilidade e Detalhes |
| :--- | :--- | :--- | :--- |
| **Detecção Web** | **Changedetection.io** | `changedetection/` | Monitoramento contínuo de alterações no DOM da SEFAZ filtrando pelo seletor CSS `#conteudoDinamico`. Emite webhook em tempo real. |
| **Orquestrador Central** | **n8n Workflow** | `alerta_zen_atual.json` | Fluxo com 54 nós integrados. Gerencia downloads, autenticação via `Header Auth`, disparos SMTP e orquestração de APIs. |
| **Daemon & Fila** | **Python 3** | `notebooklm_receiver.py` | Servidor daemon REST. Controla fila de pendências (`fila_pendencias.json`), catálogo de duplicidades (`notebooklm_catalog.json`) e atomic locks. |
| **Gatekeeper Humano** | **Hermes Agent (Telegram)** | `hermes/` | `nfe_gatekeeper.py` e `nfe_queue_poller.py`. Notifica o operador no Telegram, processa callbacks de botões inline e audita respostas. |
| **Watchdog & Autocura** | **Systemd + Python** | `ops/` | `nfe_notebooklm_watchdog.py`, timers e units systemd para renovação de sessões e prevenção de lotes órfãos/travados. |
| **Suíte de Testes** | **Python `unittest`** | `tests/` | 57 testes automatizados cobrindo sanitização de arquivos, concorrência, idempotência e integrações. |
| **Especificações** | **Specify Framework** | `specs/` | Contratos de API, modelos de dados (`data-model.md`), plano de arquitetura (`plan.md`) e guia operacional (`quickstart.md`). |

---

## 4. Detalhamento do Processo Ponta a Ponta

### 4.1. Detecção e Ingestão
* O **Changedetection.io** escaneia o Portal da SEFAZ em intervalos pré-programados.
* Ao identificar novos conteúdos no bloco `#conteudoDinamico`, dispara um webhook HTTP com payload JSON para o **n8n**.
* O n8n faz o parse dos links, identifica os arquivos anexados (PDFs de Notas Técnicas) e realiza o download temporário.

### 4.2. Enfileiramento e Controle de Idempotência
* O n8n envia os dados brutos via `POST /api/queue/add` para o **`notebooklm_receiver.py`**.
* O daemon verifica se o hash ou identificador do documento já consta em `notebooklm_catalog.json`:
  * **Se duplicado:** ignora o processamento para evitar reenvio de alertas antigos.
  * **Se novo:** gera um identificador único de lote e salva o registro na fila atômica (`fila_pendencias.json`).

### 4.3. Triagem Supervisionada (Telegram Gatekeeper)
* O **Hermes Gatekeeper** lê as pendências e publica uma mensagem no canal restrito do Telegram contendo:
  * Título oficial da publicação SEFAZ;
  * Data e número da Nota Técnica / Informe;
  * Resumo executivo dos impactos fiscais;
  * Botões interativos de ação: `[Aprovar Envio]` e `[Rejeitar / Descartar]`.
* **Se Rejeitado:** O daemon atualiza o catálogo marcando o documento como rejeitado pelo operador e finaliza o ciclo.
* **Se Aprovado:** O status muda para `APPROVED` e um webhook de retorno é disparado para o n8n.

### 4.4. Distribuição Multicanal e Armazenamento
* Após a autorização, a segunda perna do workflow do **n8n** é disparada:
  1. **E-mail Corporativo:** Gera mensagem em HTML profissional, anexa os arquivos PDFs originais e envia via servidor SMTP seguro para a lista de contatos configurada.
  2. **Google Drive:** Realiza upload com estrutura de pastas categorizadas por ano/mês e tipo de documento.
  3. **Google NotebookLM:** Faz o upload do documento para o caderno fiscal corporativo, tornando o texto pesquisável para perguntas e respostas por IA.

### 4.5. Monitoramento de Saúde (Ops & Watchdog)
* Um temporizador do **systemd** aciona periodicamente o script `nfe_notebooklm_watchdog.py`.
* O vigia inspeciona a fila em busca de itens travados, verifica a validade dos cookies de sessão do Google e reengatilha notificações caso haja falhas de rede transitórias.

---

## 5. Práticas de Segurança e Governança

1. **Human-in-the-Loop Rigoroso:** Elimina falsos positivos e disparos indevidos de comunicados fiscais para clientes ou equipes internas.
2. **Zero Secrets Commited:** O código é estritamente limpo de credenciais. Chaves de API, credenciais SMTP e tokens de bot são injetados via variáveis de ambiente e cofres do n8n.
3. **Idempotência Garantida:** Bloqueios de escrita atômica garantem que múltiplos nós ou re-execuções acidentais não gerem envio duplicado.
4. **Isolamento de Ambientes:** Repositório padronizado com `.gitignore` e `.dockerignore` configurados para evitar vazamento de caches e arquivos de fila locais.
