import { CheckCircle2, Shield } from 'lucide-react';
import { useState } from 'react';
import { api } from '../../api/client';
import type { InvestorProfileResponse, InvestorQuizQuestion } from '../../types/api';
import { Modal } from '../common/Modal';

interface InvestorProfileModalProps {
  open: boolean;
  questions: InvestorQuizQuestion[];
  onClose: () => void;
  onCompleted: (updated: InvestorProfileResponse) => void;
}

export function InvestorProfileModal({
  open,
  questions,
  onClose,
  onCompleted,
}: InvestorProfileModalProps) {
  const [step, setStep] = useState(0);
  const [answers, setAnswers] = useState<Record<string, number>>({});
  const [submitting, setSubmitting] = useState(false);

  if (!open || questions.length === 0) return null;

  const current = questions[step];
  const progress = ((step + 1) / questions.length) * 100;

  const handleSelect = async (value: number) => {
    const next = { ...answers, [current.id]: value };
    setAnswers(next);

    if (step < questions.length - 1) {
      setStep(step + 1);
      return;
    }

    setSubmitting(true);
    try {
      const updated = await api.post<InvestorProfileResponse>('/investments/profile/quiz', {
        answers: next,
      });
      setStep(0);
      setAnswers({});
      onCompleted(updated);
      onClose();
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Modal open={open} title="Teste de Perfil de Investidor" onClose={() => { setStep(0); onClose(); }}>
      <div className="space-y-4">
        <div className="flex items-center justify-between text-xs text-slate-400">
          <span className="inline-flex items-center gap-1.5 text-emerald-400">
            <Shield className="h-3.5 w-3.5" />
            Pergunta {step + 1} de {questions.length}
          </span>
          <span>{Math.round(progress)}%</span>
        </div>

        <div className="h-1.5 overflow-hidden rounded-full bg-canvas">
          <div
            className="h-full rounded-full bg-gradient-to-r from-emerald-500 to-violet-500 transition-all duration-300"
            style={{ width: `${progress}%` }}
          />
        </div>

        <p className="text-sm font-medium text-white leading-relaxed">{current.question}</p>

        <div className="space-y-2">
          {current.options.map((opt) => {
            const selected = answers[current.id] === opt.value;
            return (
              <button
                key={opt.value}
                type="button"
                disabled={submitting}
                onClick={() => handleSelect(opt.value)}
                className={`flex w-full items-center justify-between gap-3 rounded-xl border px-4 py-3 text-left text-xs transition ${
                  selected
                    ? 'border-emerald-500/50 bg-emerald-500/15 text-white'
                    : 'border-border bg-canvas/70 text-slate-200 hover:border-violet-500/40 hover:bg-violet-500/10'
                }`}
              >
                <span>{opt.label}</span>
                {selected && <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />}
              </button>
            );
          })}
        </div>

        {step > 0 && (
          <button
            type="button"
            disabled={submitting}
            onClick={() => setStep(step - 1)}
            className="text-xs text-slate-400 hover:text-white"
          >
            ← Voltar pergunta
          </button>
        )}
      </div>
    </Modal>
  );
}
