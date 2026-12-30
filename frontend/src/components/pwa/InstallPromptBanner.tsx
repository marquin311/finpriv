import { Download, Share, X } from 'lucide-react';
import { useEffect, useState } from 'react';

interface BeforeInstallPromptEvent extends Event {
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: 'accepted' | 'dismissed' }>;
}

const DISMISS_KEY = 'finpriv_install_banner_dismissed';

export function InstallPromptBanner() {
  const [deferredPrompt, setDeferredPrompt] = useState<BeforeInstallPromptEvent | null>(null);
  const [showIosTip, setShowIosTip] = useState(false);
  const [dismissed, setDismissed] = useState(() => {
    try {
      return localStorage.getItem(DISMISS_KEY) === '1';
    } catch {
      return false;
    }
  });

  useEffect(() => {
    if (dismissed) return;
    const standalone =
      window.matchMedia('(display-mode: standalone)').matches ||
      (window.navigator as unknown as { standalone?: boolean }).standalone === true;
    if (standalone) return;

    const ua = window.navigator.userAgent;
    if (/iPad|iPhone|iPod/.test(ua) && /Safari/.test(ua) && !/CriOS|FxiOS/.test(ua)) {
      setShowIosTip(true);
    }

    const handler = (e: Event) => {
      e.preventDefault();
      setDeferredPrompt(e as BeforeInstallPromptEvent);
    };
    window.addEventListener('beforeinstallprompt', handler);
    return () => window.removeEventListener('beforeinstallprompt', handler);
  }, [dismissed]);

  if (dismissed || (!deferredPrompt && !showIosTip)) return null;

  const dismiss = () => {
    setDismissed(true);
    try {
      localStorage.setItem(DISMISS_KEY, '1');
    } catch {
      /* ignore */
    }
  };

  const handleInstall = async () => {
    if (!deferredPrompt) return;
    await deferredPrompt.prompt();
    await deferredPrompt.userChoice;
    setDeferredPrompt(null);
  };

  return (
    <div className="fixed inset-x-3 bottom-20 z-40 mx-auto flex max-w-md items-center justify-between gap-3 rounded-2xl border border-emerald-500/35 bg-surface/95 px-3.5 py-2.5 shadow-xl backdrop-blur-md md:bottom-5 md:left-auto md:right-5">
      <div className="flex items-center gap-2.5 text-xs text-slate-200">
        {deferredPrompt ? (
          <Download className="h-4 w-4 shrink-0 text-emerald-400" />
        ) : (
          <Share className="h-4 w-4 shrink-0 text-emerald-400" />
        )}
        <span>
          {deferredPrompt
            ? 'Instale o FinPriv para acesso rápido e alertas.'
            : 'No Safari, toque em Compartilhar → Adicionar à Tela de Início.'}
        </span>
      </div>
      <div className="flex items-center gap-1.5 shrink-0">
        {deferredPrompt && (
          <button type="button" onClick={handleInstall} className="btn-primary py-1 px-2.5 text-[11px]">
            Instalar
          </button>
        )}
        <button type="button" onClick={dismiss} className="rounded p-1 text-slate-400 hover:text-white" aria-label="Fechar">
          <X className="h-3.5 w-3.5" />
        </button>
      </div>
    </div>
  );
}
