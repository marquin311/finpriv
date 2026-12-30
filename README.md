# FinPriv — Gestão Financeira Pessoal (Privacy-by-Design + IA + PWA)

Aplicativo completo de **Gestão Financeira Pessoal** responsivo (PWA instalável no celular e no desktop), construído com foco estrito em privacidade (*privacy-by-design*): seus dados bancários reais ficam **exclusivamente no SQLite local** (pronto para migrar para PostgreSQL via `DATABASE_URL`), enquanto a Inteligência Artificial e o conector externo Read-Only (REST + MCP) acessam **apenas uma Cópia Limpa anonimizada**, sem nomes reais, CPFs/CNPJs, números de conta/cartão ou nomes de bancos.

---

## 1. Arquitetura e Regra Inegociável ("Cópia Limpa")

```text
Pluggy (Open Finance) / OFX / CSV / Manual / Seed
        ↓
Motor de Categorização (Regras do Usuário → MCC → Heurística → Revisão)
        ↓
SQLite Local (dados completos com PII íntegro)
        ↓
app/privacy/sanitizer.py  (Allowlist + AliasRegistry + Scrubber + Gate Outbound)
        ↓
Cópia Limpa (Banco_A, Cartao_1, Pessoa_01, Credor_1 — ZERO PII)
   ├── Pipeline IA de 3 papéis (Investigador → Redator → Memória)
   └── API Read-Only (/api/v1/readonly/*) ──► Servidor MCP (Claude Desktop)
```

- **O que é mascarado/removido:** nomes reais de pessoas físicas (ex.: Pix), CPFs/CNPJs, números de contas/cartões, endereços, CEPs, telefones, e-mails, chaves Pix aleatórias e nomes de instituições (trocados por `Banco_A`, `Cartao_1`, `Pessoa_01`, `Credor_1`).
- **O que permanece íntegro:** datas, valores, tipo (entrada/saída/transferência), categoria, subcategoria, código MCC, orçamento, metas, dívidas e saldos agregados.

---

## 2. Como Rodar Localmente

### Opção A — Script automático (Windows PowerShell)
```powershell
.\scripts\dev.ps1
```

### Opção B — Script automático (Linux / macOS)
```bash
chmod +x scripts/dev.sh
./scripts/dev.sh
```

### Opção C — Docker Compose
```bash
cp .env.example .env
docker compose up --build
```
- **App PWA (Docker):** `http://localhost:8080`
- **App PWA (Dev):** `http://localhost:5173`
- **API Docs (Swagger):** `http://localhost:8000/docs`

### Credenciais do Modo Demonstração (`SEED_MOCK_DATA=true`)
- **E-mail:** `admin@finpriv.local`
- **Senha:** `FinPriv@2026!`

O seed gera 3 meses de transações realistas fictícias (incluindo Pix com nomes/CPFs fictícios para validar o sanitizador), faturas de cartão, 3 dívidas, Reserva de Emergência automática, metas, orçamentos nas faixas verde/amarela/vermelha e itens na fila de revisão.

---

## 3. Configuração da Camada de IA (Gemini padrão + outros opcionais)

Copie `.env.example` para `.env`. Por padrão, o **Google Gemini** é o provedor ativo para os 3 papéis:

```env
AI_PROVIDER=gemini
AI_MOCK_FALLBACK=true

AI_MODEL_INVESTIGATOR=gemini-flash-latest
AI_MODEL_WRITER=gemini-flash-latest
AI_MODEL_MEMORY=gemini-flash-lite-latest

GEMINI_API_KEY=sua_chave_aqui
```

### Trocar provedor por papel (Opcional: Groq / OpenRouter / Anthropic)
Você pode combinar provedores diferentes definindo `AI_PROVIDER_INVESTIGATOR`, `AI_PROVIDER_WRITER` e `AI_PROVIDER_MEMORY`:
```env
AI_PROVIDER_INVESTIGATOR=groq
AI_MODEL_INVESTIGATOR=openai/gpt-oss-120b
GROQ_API_KEY=...

AI_PROVIDER_WRITER=openrouter
AI_MODEL_WRITER=anthropic/claude-3.5-sonnet
OPENROUTER_API_KEY=...
```

> Enquanto `GEMINI_API_KEY` estiver vazia e `AI_MOCK_FALLBACK=true`, o app utiliza um analisador local determinístico sobre a Cópia Limpa para que você possa testar todo o fluxo de chat e memória imediatamente.

---

## 4. Entrada de Dados: OFX, CSV e Open Finance (Pluggy)

- **Fallback imediato (sem chaves bancárias):** na aba **Lançamentos**, clique em **Importar OFX/CSV** (suporte a SGML/XML OFX brasileiro e CSV com `;` ou `,`, deduplicação automática) ou **Novo** para lançamento manual.
- **Open Finance (Pluggy):** preencha `PLUGGY_CLIENT_ID`, `PLUGGY_CLIENT_SECRET`, `PLUGGY_WEBHOOK_SECRET`, `PLUGGY_WEBHOOK_URL` e `PLUGGY_ITEM_IDS` no `.env` (apenas no servidor — nunca exponha no frontend). O app expõe:
  - Status (sem expor chaves): `GET /api/v1/pluggy/status`
  - Connect Token (para abrir o Pluggy Connect Widget com segurança): `POST /api/v1/pluggy/connect-token` (alias: `POST /api/connect-token`)
  - Sync de item após conexão: `POST /api/v1/pluggy/items/{item_id}/sync`
  - Webhook assíncrono (responde HTTP 200 imediato e processa `item/created`, `item/updated`, `transactions/*` e `item/error` em background): `POST /api/v1/webhooks/pluggy` (alias: `POST /api/webhooks/pluggy`)
  - Sync manual: `POST /api/v1/sync/pluggy`
  - Job diário agendado automaticamente via `APScheduler` (`PLUGGY_SYNC_HOUR`:`PLUGGY_SYNC_MINUTE`).

---

## 5. Conector Externo Read-Only (API REST e Servidor MCP)

Endpoints **estritamente `GET`** autenticados por `READONLY_API_KEY` (header `X-Readonly-Api-Key` ou `Authorization: Bearer`):
- `GET /api/v1/readonly/summary?month=YYYY-MM`
- `GET /api/v1/readonly/transactions?month=YYYY-MM&category=&limit=100`
- `GET /api/v1/readonly/budgets?month=YYYY-MM`
- `GET /api/v1/readonly/goals`
- `GET /api/v1/readonly/debts`
- `GET /api/v1/readonly/investments?month=YYYY-MM`
- `GET /api/v1/readonly/memory`

### Conectar ao Claude Desktop via MCP
1. Instale as dependências em `mcp_server/`:
   ```bash
   pip install mcp httpx
   ```
2. Copie a configuração de `mcp_server/claude_desktop_config.example.json` para o arquivo de configuração do Claude Desktop, ajustando `READONLY_API_KEY` para o mesmo valor do seu `.env`.

---

## 6. Testes Automatizados (Incluindo Prova de Não-Vazamento de PII)

```powershell
cd backend
.\.venv\Scripts\pytest.exe -v
```

A suíte valida:
- Autenticação Argon2id, cookie `HttpOnly` e bloqueio `HTTP 429` após 5 tentativas falhas.
- Categorização (Regras → MCC → Heurística → Revisão) e importadores OFX/CSV idempotentes.
- **Sanitizador "Cópia Limpa":** prova que **nenhum** nome real, CPF, CNPJ, conta, cartão, banco, e-mail, telefone ou endereço vaza no payload enviado à IA ou à API Read-Only.
- Pipeline de 3 papéis (Investigador → Redator → Memória) e re-sanitização de memórias.
- Bloqueio de métodos de escrita (`405`) e autenticação separada na API `/api/v1/readonly/*`.

---

## 7. Segurança na Interface
- **Privacidade Visual (Blur):** clique no ícone de olho no cabeçalho para ocultar/exibir instantaneamente todos os valores monetários (incluindo gráficos). A preferência é persistida em `localStorage`.
- **PWA Instalável:** no Chrome/Edge/Safari, use **"Instalar aplicativo"** / **"Adicionar à tela de início"** para usar em tela cheia no celular e no PC.
