# FinPriv — Gestão Financeira Pessoal (Privacy-by-Design + IA 360° + PWA)

**FinPriv** é um aplicativo completo de **Gestão Financeira Pessoal**, responsivo e instalável como **PWA** no **Android, iPhone (iOS) e PC (Windows/macOS/Linux)**, construído sob o princípio estrito de ***privacy-by-design***: seus dados pessoais identificáveis (nomes reais, CPFs/CNPJs, números de contas/cartões, e-mails, telefones, endereços e nomes de bancos/corretoras) **nunca** são enviados para modelos de Inteligência Artificial, servidores externos Read-Only/MCP ou notificações Web Push.

---

## 1. Arquitetura e Regra Inegociável ("Cópia Limpa")

```mermaid
flowchart TD
    In["Open Finance (Pluggy) · OFX / CSV · Cadastro Manual · Seed Demo"]
    Cat["Motor de Categorização<br/>(Regras → MCC → Heurística → Fila de Revisão)"]
    Rec["Reconciliador Interno<br/>(Transferências, Faturas e Mov. CDB/Porquinho)"]
    DB["Banco Local SQLite ou Supabase PostgreSQL<br/>(Dados completos + RLS bloqueado p/ API pública)"]
    San["app/privacy/sanitizer.py<br/>(Allowlist + AliasRegistry + Scrubber + Gate Outbound)"]
    Clean["Cópia Limpa (ZERO PII)<br/>Banco_A · Cartao_1 · Pessoa_01 · Credor_1 · Corretora_A"]
    AI["Assistente IA 360°<br/>(Investigador → Redator → Memória + Action Cards)"]
    RO["API Read-Only (/api/v1/readonly/*)<br/>→ Servidor MCP (Claude Desktop)"]
    Push["Notificações Web Push (VAPID)<br/>(Alertas discretos sem PII/valores por padrão)"]

    In --> Cat --> Rec --> DB
    DB --> San --> Clean
    Clean --> AI
    Clean --> RO
    DB --> Push
```

| O que é mascarado/removido na Cópia Limpa | O que permanece íntegro |
| :--- | :--- |
| Nomes reais de pessoas físicas (ex.: Pix/TED) → `Pessoa_01` | Datas e competências (mês atual + próximo mês) |
| CPFs, CNPJs, e-mails, telefones, CEPs, endereços e chaves Pix UUID | Valores, tipo (`income`/`expense`/`transfer`) e parcelas |
| Nomes de bancos, corretoras e cartões → `Banco_A`, `Cartao_1`, `Corretora_A` | Categoria, subcategoria e código MCC |
| Números de contas/cartões e descrições brutas de extratos | Orçamentos, metas, dívidas, saldos agregados e carteira agrupada |
| Credores de dívidas → `Credor_1` e recorrências → `Recorrencia_01` | Rendimentos estimados (d.u./sem./mês/ano), taxas BCB e perfil de investidor |

> **Gate Outbound (`assert_clean_payload`):** antes de sair do servidor para qualquer LLM ou endpoint `/readonly`, o payload inteiro passa por validação estrita e dispara `PrivacyViolationError` se detectar qualquer vazamento.

---

## 2. Funcionalidades Completas

### 6 Telas Integradas (Mobile Bottom Bar + Desktop Sidebar)
1. **Início (Saúde, Dívidas e Decisões):**
   - Score de saúde financeira do mês (`0–100`), receitas, despesas, saldo livre projetado, taxa de poupança e patrimônio líquido.
   - **Central de Decisões do Mês:** conecta caixa, fatura do cartão, aporte mensal das metas, carteira livre para objetivos e rendimento líquido estimado/mês, exibindo até 3 recomendações acionáveis.
   - Painel de contas, faturas abertas de cartão (limite, uso e vencimento), **Dívidas e Parcelamentos** e **Recorrências e Próximos Vencimentos**.
   - Botão **Conectar Banco (Pluggy)** e **Sincronizar** direto da tela inicial.
2. **Lançamentos (Filtros e Revisão):**
   - Busca e filtros combinados (período/todos os meses, conta/cartão, categoria, tipo e status *"Pendente de revisão"*).
   - Edição rápida de categoria, criação de **regra automática** a partir de um lançamento, reconciliação de transferências/faturas, cadastro manual e importador **OFX/CSV** brasileiro idempotente.
3. **Painel (Gráficos do Mês):**
   - Gráficos interativos com **Recharts**: gastos por categoria (donut + variação vs. mês anterior), evolução do saldo no mês, fluxo de caixa diário (receita vs. despesa) e histórico mensal.
4. **Carteira e Rendimentos (BCB + B3 / brapi.dev):**
   - Visão **Agrupado** expansível por ativo/taxa (ocultando posições resgatadas `R$ 0,00` por padrão) com alternância para visão **Por lote**.
   - **Quanto sua carteira está rendendo:** estimativa **por dia útil (1 d.u.)**, **por semana (5 d.u.)**, **por mês (21 d.u.)** (bruto e líquido estimado de IR) e **projeção 12 meses** usando taxas oficiais do **Banco Central (BCB SGS: Selic, CDI, IPCA 12m)**.
   - Histórico real de evolução via snapshots diários (`investment_snapshots`).
   - **Alocado em Metas vs. Livre para novos objetivos**.
   - **Perfil de Investidor** (questionário de 5 perguntas: *Conservador*, *Moderado* ou *Arrojado*) comparando carteira atual vs. alvo.
   - **Oportunidades Reais de Mercado (BCB + B3):** 16 ativos líquidos pré-curados (**7 FIIs** com `DY 12m %` e último dividendo, **6 ETFs** e **3 ações** com faixa de 52 semanas), abas de filtro (`Recomendados`, `FIIs`, `ETFs`, `Ações`, `Renda Fixa`), **Simulador de Cesta (ETFs & FIIs)** em cotas inteiras, **busca ao vivo na B3** e botão **+ Carteira**.
5. **Metas e Reserva:**
   - **Reserva de Emergência** calculada automaticamente sobre o custo de vida médio dos últimos 3 meses (somando liquidez livre sem dupla contagem).
   - CRUD completo (**Criar, Editar, Aportar e Excluir** com confirmação).
   - **Vínculo Carteira ↔ Metas:** reserve investimentos inteiros ou valores parciais para cada meta.
   - Planejamento assistido por IA (*"Quero uma moto de R$ 12.000"*, *"Quero financiar um apartamento de R$ 250.000"*).
6. **Plano Mensal (Orçamento):**
   - Comparativo **Orçado vs. Realizado** com barras verde/amarelo (≥ 80%)/vermelho (≥ 100%).
   - **Equação do Mês:** `Receita média (3m) − Fixos/Cartão − Aporte mensal das metas = Margem para orçar` e sobra projetada.
   - Alerta quando gastos fixos/cartão já excedem o teto da categoria, cópia do mês anterior, remoção individual e botão **Limpar mês**.
   - Geração automática por IA usando a média real dos últimos 3 meses (inclusive para meses futuros!).

### Assistente IA 360° (Pipeline de 3 Papéis)
- **Investigador (`AI_MODEL_INVESTIGATOR`):** analisa a Cópia Limpa completa (mês atual + `next_month_preview`, médias de 3 meses, recorrências anonimizadas, carteira consolidada + rendimentos + taxas BCB, metas/vínculos, perfil de investidor e `market_reference_fiis_etfs`).
- **Redator (`AI_MODEL_WRITER`):** transforma o diagnóstico técnico em resposta objetiva em pt-BR com Markdown rico e **Action Cards** clicáveis para adicionar metas ou tetos de orçamento diretamente no app.
- **Memória (`AI_MODEL_MEMORY`):** extrai e mantém fatos/preferências duradouras sem PII na tabela `ai_memory` (editável/removível pelo usuário).
- Provedor padrão: **Google Gemini** (`gemini-flash-latest` / `gemini-flash-lite-latest`), agnóstico e configurável via `.env` para **Groq**, **OpenRouter** ou **Anthropic**.

### Notificações Web Push & Central de Alertas (🔔)
- Service Worker customizado ([frontend/src/sw.ts](frontend/src/sw.ts)) com suporte offline + eventos nativos `push` e `notificationclick` (deep-link direto para `/?tab=...`).
- **6 gatilhos automáticos deduplicados:** fatura do cartão vencendo, parcela de dívida, orçamento ≥ 80% e ≥ 100%, fila de revisão (≥ 5 itens), marcos de meta (50%/80%/100%) e erro no sync da Pluggy.
- **Modo discreto por padrão:** `show_amounts=false` evita exibir valores em R\$ na tela bloqueada (configurável dentro da gaveta de alertas).
- Endpoint `POST /api/v1/notifications/cron/run` protegido por `X-Cron-Secret` para automações diárias em nuvem.

### Segurança, Acesso e Privacidade Visual
- Hash **Argon2id**, JWT em cookie **`HttpOnly`** (`SameSite=lax`, `Secure` em produção) e **rate limiting** contra força bruta (`HTTP 429` após 5 tentativas falhas).
- Troca segura de e-mail e senha dentro do app (**Configurações → Conta & Senha** via `PUT /api/v1/auth/credentials`).
- **Privacidade Visual (Blur global):** botão de olho no cabeçalho aplica desfoque em todos os valores monetários e gráficos (persistido em `localStorage`).
- **Backup e Exportação:** exportação completa em JSON e CSV + limpeza seletiva de dados fictícios (preservando conexões Pluggy).

---

## 3. Stack Tecnológica

- **Backend:** Python 3.11+, FastAPI, SQLAlchemy 2.0, Alembic, Pydantic v2, APScheduler, `psycopg[binary]` (PostgreSQL/Supabase), `pywebpush` (VAPID), `argon2-cffi`, `PyJWT`, `httpx`.
- **Frontend:** React 18, TypeScript, Vite 6, Tailwind CSS, Lucide Icons, Recharts, `vite-plugin-pwa` (`injectManifest` + Workbox), `react-pluggy-connect`.
- **Banco de Dados:** SQLite (local/dev) e **Supabase PostgreSQL** (produção, com RLS ativado bloqueando acesso público).
- **Deploy em Nuvem:** **Render** (Backend Docker via [render.yaml](render.yaml)) + **Vercel** (Frontend PWA com proxy `/api/*` via [frontend/vercel.json](frontend/vercel.json)) + **Supabase** (PostgreSQL).
- **Integrações:** Pluggy (Open Finance), Banco Central (BCB SGS, sem chave), brapi.dev (cotações B3/FIIs/ETFs), Google Gemini / Groq / OpenRouter / Anthropic, Servidor **MCP** para Claude Desktop.

---

## 4. Estrutura do Projeto

```text
Finanças/
├── backend/
│   ├── alembic/versions/          # Migrações 0001 → 0005 (SQLite e PostgreSQL)
│   ├── app/
│   │   ├── ai/                    # Pipeline 3 papéis (prompts, providers, pipeline)
│   │   ├── api/v1/                # Rotas REST (auth, transactions, planning, investments, notifications, ai, readonly)
│   │   ├── models/                # SQLAlchemy 2.0 (users, finance, planning, investments, notifications, ai)
│   │   ├── privacy/               # Sanitizador Cópia Limpa + padrões PII + gate outbound
│   │   ├── schemas/               # Contratos Pydantic v2 (incl. clean_copy.py)
│   │   ├── security/              # Argon2id, JWT HttpOnly, rate limit, readonly API key
│   │   └── services/              # Analytics 360°, categorizer, importers, market_data, notifications, pluggy, reconciler, scheduler
│   ├── scripts/
│   │   ├── generate_vapid.py      # Gera chaves VAPID + CRON_SECRET + SECRET_KEY
│   │   ├── migrate_sqlite_to_postgres.py  # Migra SQLite local → Supabase com verificação de contagens
│   │   └── supabase_lockdown_rls.sql      # Ativa RLS e bloqueia anon/authenticated no Supabase
│   ├── tests/                     # 52 testes automatizados (pytest)
│   ├── Dockerfile                 # Pronto para Render / Cloud Run (${PORT:-8000})
│   └── pyproject.toml
├── frontend/
│   ├── public/icons/              # Ícones PWA (192, 512, maskable, apple-touch-icon)
│   ├── src/
│   │   ├── api/                   # Cliente fetch com cookies HttpOnly
│   │   ├── components/            # AppShell, AiAssistantDrawer, NotificationsDrawer, SettingsDrawer, InstallPromptBanner, OpenFinanceConnect, InvestorProfileModal
│   │   ├── contexts/              # AuthContext, PrivacyContext (Blur global)
│   │   ├── pages/                 # HomePage, TransactionsPage, DashboardPage, InvestmentsPage, GoalsPage, PlanPage, LoginPage
│   │   ├── sw.ts                  # Service Worker customizado (Workbox + Web Push + deep-link)
│   │   └── types/                 # Tipagens TypeScript da API
│   ├── vercel.json                # Proxy /api/* + SPA rewrite + no-cache em /sw.js
│   └── vite.config.ts             # Configuração Vite + VitePWA (injectManifest)
├── mcp_server/                    # Servidor MCP Python apontando para /api/v1/readonly/*
├── scripts/                       # dev.ps1 (Windows) e dev.sh (Linux/macOS)
├── docker-compose.yml             # Execução local completa em containers
├── render.yaml                    # Blueprint de deploy do backend no Render
├── DEPLOY_NUVEM.md                # Guia passo a passo Supabase + Render + Vercel + Push
└── .env.example                   # Modelo de variáveis de ambiente
```

---

## 5. Como Rodar Localmente

### Opção A — Windows (PowerShell)
```powershell
.\scripts\dev.ps1
```

### Opção B — Linux / macOS
```bash
chmod +x scripts/dev.sh
./scripts/dev.sh
```

### Opção C — Docker Compose
```bash
cp .env.example .env
docker compose up --build
```
- **App PWA (Dev):** `http://localhost:5173`
- **App PWA (Docker):** `http://localhost:8080`
- **Swagger API:** `http://localhost:8000/docs`

> Ao iniciar com `SEED_MOCK_DATA=true`, o banco local é populado com 3 meses de dados fictícios (incluindo Pix com CPFs/nomes falsos para testar o sanitizador). Para uso real, defina `SEED_MOCK_DATA=false` e altere suas credenciais imediatamente em **Configurações → Conta & Senha**.

---

## 6. Deploy na Nuvem (Celular + PC) e Instalação PWA

Consulte o guia completo passo a passo em **[DEPLOY_NUVEM.md](DEPLOY_NUVEM.md)**:
1. **Supabase (PostgreSQL):** rode `backend/scripts/migrate_sqlite_to_postgres.py --target-url "<SESSION_POOLER_URL>"` e aplique `backend/scripts/supabase_lockdown_rls.sql`.
2. **Chaves Push & Segredos:** gere `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `CRON_SECRET` e `SECRET_KEY` com `backend/scripts/generate_vapid.py`.
3. **Render (Backend):** importe o repositório usando [render.yaml](render.yaml) e configure as variáveis de ambiente (incluindo `CORS_ORIGINS` com a URL da Vercel).
4. **Vercel (Frontend PWA):** importe o mesmo repositório com **Root Directory = `frontend`** (proxy `/api/*` já configurado em [frontend/vercel.json](frontend/vercel.json)).
5. **Instalação no dispositivo:**
   - **Android (Chrome):** toque em **Instalar** no banner ou no menu `⋮`.
   - **iPhone (iOS 16.4+):** abra no **Safari** → **Compartilhar → Adicionar à Tela de Início** (necessário para habilitar Web Push no iOS).
   - **Windows (Chrome / Edge):** clique em **Instalar aplicativo** na barra de endereço.

---

## 7. Variáveis de Ambiente Principais

Veja todos os campos comentados em [.env.example](.env.example):

| Grupo | Variáveis | Observação |
| :--- | :--- | :--- |
| **Banco** | `DATABASE_URL` | SQLite local ou URL *Session Pooler* do Supabase (`postgres://` é convertido automaticamente para `postgresql+psycopg://` com SSL) |
| **Segurança** | `SECRET_KEY`, `COOKIE_SECURE`, `COOKIE_SAMESITE`, `CORS_ORIGINS` | Use `COOKIE_SECURE=true` em HTTPS |
| **IA (3 Papéis)** | `AI_PROVIDER`, `AI_MODEL_INVESTIGATOR`, `AI_MODEL_WRITER`, `AI_MODEL_MEMORY`, `GEMINI_API_KEY` | Opcionais: `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `ANTHROPIC_API_KEY`, `AI_MOCK_FALLBACK` |
| **Open Finance** | `PLUGGY_CLIENT_ID`, `PLUGGY_CLIENT_SECRET`, `PLUGGY_WEBHOOK_SECRET`, `PLUGGY_WEBHOOK_URL` | Sempre server-side; OFX/CSV e lançamento manual funcionam sem chaves |
| **Mercado B3** | `BRAPI_TOKEN` | Opcional; libera cotações completas de FIIs/ETFs e DY 12m (taxas BCB Selic/CDI/IPCA não exigem chave) |
| **Push & Cron** | `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT`, `CRON_SECRET` | Geradas por `backend/scripts/generate_vapid.py` |
| **Read-Only / MCP** | `READONLY_API_KEY` | Token separado exclusivo para `/api/v1/readonly/*` |

---

## 8. Conector Externo Read-Only (REST + Servidor MCP)

Todos os endpoints abaixo aceitam **apenas `GET`** e exigem `X-Readonly-Api-Key` (ou `Authorization: Bearer`):
- `GET /api/v1/readonly/summary?month=YYYY-MM`
- `GET /api/v1/readonly/transactions?month=YYYY-MM&category=&limit=100`
- `GET /api/v1/readonly/budgets?month=YYYY-MM`
- `GET /api/v1/readonly/goals?month=YYYY-MM`
- `GET /api/v1/readonly/debts`
- `GET /api/v1/readonly/investments?month=YYYY-MM`
- `GET /api/v1/readonly/memory`

Para conectar ao **Claude Desktop**, instale `pip install mcp httpx` em `mcp_server/` e adapte [mcp_server/claude_desktop_config.example.json](mcp_server/claude_desktop_config.example.json).

---

## 9. Testes Automatizados e Build

### Backend (`52` testes cobrindo privacidade, IA, Pluggy, integração 360°, notificações e auth)
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```

### Frontend (TypeScript + Vite + Service Worker Push)
```powershell
cd frontend
npm run build
```
O build valida `tsc --noEmit`, gera o bundle otimizado e compila `dist/sw.js` (`injectManifest`) e `dist/manifest.webmanifest`.
