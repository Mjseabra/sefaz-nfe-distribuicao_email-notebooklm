# Legado — Arquitetura v1 (Automação NotebookLM)

Estes arquivos pertencem à **v1** do monitoramento SEFAZ NF-e, que incluía indexação automatizada no Google NotebookLM via cookies/sessão (`notebooklm_receiver.py`, watchdog e timers).

Eles foram movidos para esta pasta apenas como **referência histórica** após a migração para a **v2** ([README principal](../../README.md)).

### Motivo da descontinuação da automação NotebookLM

Não há uma ferramenta ou API nativa estável para indexar fontes no Gemini Notebook / NotebookLM. A automação via cookies interrompia frequentemente o fluxo por expiração de sessão e redirecionamentos de autenticação. Na v2, o envio para o Gemini Notebook passa a ser **manual** a partir dos arquivos já organizados no Google Drive.
