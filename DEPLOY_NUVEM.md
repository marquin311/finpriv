# Deploy na Nuvem — FinPriv (Supabase + Render + Vercel + PWA Push)

Este guia coloca o **FinPriv** no ar 24h em **HTTPS** para instalar no **Android, iPhone (iOS) e PC (Windows)** com **Notificações Web Push nativas** e **zero vazamento de PII**.

---

## 1. Banco de Dados no Supabase (PostgreSQL)

1. Crie (ou restaure) um projeto no Supabase.
2. Em **Connect → Connection string → Session pooler** (compatível com IPv4 do Render), copie a URL `postgresql://postgres.<ref>:<SENHA>@aws-0-<regiao>.pooler.supabase.com:5432/postgres`.
3. No terminal local (`e:\Finanças\backend`), migre seus dados reais do `finance.db` para o Supabase:
   ```powershell
   .\.venv\Scripts\python.exe scripts\migrate_sqlite_to_postgres.py --target-url "postgresql://..."
   ```
   O script roda `alembic upgrade head`, copia todas as tabelas em ordem segura, atualiza as sequences e mostra **apenas contagens** (zero PII).
4. Abra o **SQL Editor** do Supabase e execute o arquivo:
   - [supabase_lockdown_rls.sql](backend/scripts/supabase_lockdown_rls.sql)
   Isso ativa **RLS** em todas as tabelas e bloqueia acesso público pela API REST do Supabase.

---

## 2. Gerar chaves de Notificação Push (VAPID) e Segredos

No terminal (`e:\Finanças\backend`):
```powershell
.\.venv\Scripts\python.exe scripts\generate_vapid.py
```
Guarde `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `CRON_SECRET` e `SECRET_KEY`.

---

## 3. Backend FastAPI no Render

1. Suba o repositório para o **GitHub** (privado — o `.env` e o `finance.db` **não** devem ir para o Git!).
2. No **Render**, clique em **New → Blueprint** e selecione seu repositório (ele lerá automaticamente o [render.yaml](render.yaml)).
3. Preencha as variáveis secretas no painel do Render:
   - `DATABASE_URL` (Session Pooler do Supabase)
   - `SECRET_KEY`, `CRON_SECRET`, `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT`
   - `GEMINI_API_KEY`, `BRAPI_TOKEN`
   - `PLUGGY_CLIENT_ID`, `PLUGGY_CLIENT_SECRET`, `PLUGGY_WEBHOOK_URL` (`https://<seu-app>.onrender.com/api/v1/webhooks/pluggy`)
   - `CORS_ORIGINS` (`https://<seu-app>.vercel.app`)
4. Após o deploy, confirme em `https://<seu-app>.onrender.com/api/v1/health` → `{"status":"ok","privacy_mode":"clean-copy-strict"}`.

### Cron Diário (Alertas + Sync Pluggy)
No plano gratuito do Render o servidor pode dormir após inatividade. Configure um agendamento gratuito (ex.: **cron-job.org** ou **GitHub Actions**) chamando uma vez por dia:
- **Método:** `POST`
- **URL:** `https://<seu-app>.onrender.com/api/v1/notifications/cron/run`
- **Header:** `X-Cron-Secret: <SEU_CRON_SECRET>`

---

## 4. Frontend PWA na Vercel

1. Se a URL do seu Render não for `https://finpriv-api.onrender.com`, ajuste o campo `destination` em [frontend/vercel.json](frontend/vercel.json).
2. Na **Vercel**, importe o mesmo repositório com **Root Directory = `frontend`**.
3. Faça o deploy. O proxy `/api/*` mantém frontend e backend no mesmo domínio HTTPS (necessário para cookies `HttpOnly` no iOS Safari).

---

## 5. Instalar como App e Ativar Notificações

- **Android (Chrome):** abra a URL da Vercel → toque em **"Instalar App"** (no banner ou menu `⋮`).
- **iPhone (iOS 16.4+):** abra no **Safari** → **Compartilhar → Adicionar à Tela de Início** → abra pelo ícone na tela inicial.
- **Windows (Chrome / Edge):** clique no ícone **Instalar aplicativo** na barra de endereço.
- **Ativar Alertas:** dentro do FinPriv instalado, toque no **sino (🔔)** no topo → **"Ativar notificações neste dispositivo"** → **"Testar notificação"**.
  - Por padrão, as notificações são **discretas** (sem valores em R\$ na tela bloqueada). Você pode ligar *"Mostrar valores"* dentro da própria gaveta de alertas.
