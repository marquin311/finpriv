import { CheckCircle2, Link2, Loader2, ShieldAlert } from 'lucide-react';
import { useState } from 'react';
import { PluggyConnect } from 'react-pluggy-connect';
import { api, ApiError } from '../../api/client';
import { Modal } from '../common/Modal';

interface OpenFinanceConnectProps {
  onConnected?: () => void;
  label?: string;
  className?: string;
}

export function OpenFinanceConnect({
  onConnected,
  label = 'Conectar banco',
  className = '',
}: OpenFinanceConnectProps) {
  const [connectToken, setConnectToken] = useState('');
  const [loadingToken, setLoadingToken] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [statusModal, setStatusModal] = useState<{
    kind: 'success' | 'error';
    title: string;
    message: string;
  } | null>(null);

  const includeSandbox = import.meta.env.VITE_PLUGGY_SANDBOX !== 'false';

  const handleOpen = async () => {
    setLoadingToken(true);
    try {
      const data = await api.post<{ accessToken: string }>('/pluggy/connect-token', {});
      setConnectToken(data.accessToken);
    } catch (err) {
      const detail =
        err instanceof ApiError
          ? err.message
          : 'Não foi possível iniciar a conexão Open Finance.';
      setStatusModal({
        kind: 'error',
        title: 'Pluggy não disponível',
        message: `${detail} Verifique se PLUGGY_CLIENT_ID e PLUGGY_CLIENT_SECRET estão configurados no arquivo .env do servidor (nunca no navegador).`,
      });
    } finally {
      setLoadingToken(false);
    }
  };

  const handleSuccess = async (itemData: { item: { id: string } }) => {
    const itemId = itemData?.item?.id;
    setConnectToken('');
    if (!itemId) {
      setStatusModal({
        kind: 'error',
        title: 'Conexão incompleta',
        message: 'O widget não retornou o identificador da conexão (itemId).',
      });
      return;
    }

    setSyncing(true);
    try {
      const res = await api.post<{
        status: string;
        imported?: number;
        skipped?: number;
        investments_synced?: number;
        transfers_reconciled?: number;
        error?: string;
      }>(`/pluggy/items/${itemId}/sync`);

      if (res.status === 'success') {
        setStatusModal({
          kind: 'success',
          title: 'Banco conectado!',
          message: `Sincronização concluída: ${res.imported ?? 0} lançamento(s) novo(s), ${res.investments_synced ?? 0} investimento(s) e ${res.transfers_reconciled ?? 0} transferência(s)/fatura(s) reconciliada(s).`,
        });
        onConnected?.();
      } else {
        setStatusModal({
          kind: 'error',
          title: 'Aviso na sincronização',
          message: res.error || `Status retornado pela Pluggy: ${res.status}`,
        });
      }
    } catch (err) {
      setStatusModal({
        kind: 'error',
        title: 'Falha ao sincronizar',
        message: err instanceof Error ? err.message : 'Erro ao sincronizar lançamentos do banco.',
      });
    } finally {
      setSyncing(false);
    }
  };

  return (
    <>
      <button
        type="button"
        onClick={handleOpen}
        disabled={loadingToken || syncing}
        className={`btn-ghost text-xs py-1.5 px-2.5 ${className}`}
      >
        {loadingToken || syncing ? (
          <Loader2 className="h-3.5 w-3.5 animate-spin text-emerald-400" />
        ) : (
          <Link2 className="h-3.5 w-3.5 text-emerald-400" />
        )}
        <span>{syncing ? 'Sincronizando...' : loadingToken ? 'Abrindo...' : label}</span>
      </button>

      {connectToken && (
        <PluggyConnect
          connectToken={connectToken}
          includeSandbox={includeSandbox}
          onClose={() => setConnectToken('')}
          onSuccess={handleSuccess}
          onError={async (error) => {
            setConnectToken('');
            const raw = JSON.stringify(error || {});
            const errMsg = (error as { message?: string })?.message || '';
            if (raw.includes('ITEM_USER_ALREADY_EXISTS') || errMsg.includes('ITEM_USER_ALREADY_EXISTS')) {
              setSyncing(true);
              try {
                const res = await api.post<{
                  status: string;
                  items_count?: number;
                  imported?: number;
                  investments_synced?: number;
                }>('/sync/pluggy');
                setStatusModal({
                  kind: 'success',
                  title: 'Banco já conectado!',
                  message: `Recuperamos sua conexão existente (${res.items_count ?? 0} banco(s)) e sincronizamos ${res.imported ?? 0} lançamento(s) e ${res.investments_synced ?? 0} investimento(s).`,
                });
                onConnected?.();
              } catch (err) {
                setStatusModal({
                  kind: 'error',
                  title: 'Conexão já existente',
                  message:
                    err instanceof Error
                      ? err.message
                      : 'Este banco já está conectado na Pluggy. Use o botão Sincronizar.',
                });
              } finally {
                setSyncing(false);
              }
              return;
            }
            setStatusModal({
              kind: 'error',
              title: 'Erro no Pluggy Connect',
              message: errMsg || 'Não foi possível concluir a autenticação bancária.',
            });
          }}
        />
      )}

      <Modal
        open={!!statusModal}
        title={statusModal?.title ?? ''}
        onClose={() => setStatusModal(null)}
      >
        <div className="space-y-4">
          <div
            className={`flex items-start gap-2.5 rounded-xl border p-3 text-xs ${
              statusModal?.kind === 'success'
                ? 'border-emerald-500/35 bg-emerald-500/10 text-emerald-200'
                : 'border-amber-500/35 bg-amber-500/10 text-amber-200'
            }`}
          >
            {statusModal?.kind === 'success' ? (
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
            ) : (
              <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
            )}
            <p className="leading-relaxed">{statusModal?.message}</p>
          </div>
          <button
            type="button"
            onClick={() => setStatusModal(null)}
            className="btn-primary w-full"
          >
            Entendi
          </button>
        </div>
      </Modal>
    </>
  );
}
