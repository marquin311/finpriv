import { ChevronLeft, ChevronRight } from 'lucide-react';
import { formatMonthLabel, shiftMonthISO } from '../../api/client';

interface MonthPickerProps {
  month: string;
  onChange: (next: string) => void;
}

export function MonthPicker({ month, onChange }: MonthPickerProps) {
  return (
    <div className="inline-flex items-center gap-1 rounded-xl border border-border bg-surface px-1.5 py-1">
      <button
        type="button"
        onClick={() => onChange(shiftMonthISO(month, -1))}
        className="rounded-lg p-1 text-slate-400 transition hover:bg-elevated hover:text-white"
        aria-label="Mês anterior"
      >
        <ChevronLeft className="h-4 w-4" />
      </button>
      <span className="min-w-[126px] text-center text-xs sm:text-sm font-medium capitalize text-slate-100">
        {formatMonthLabel(month)}
      </span>
      <button
        type="button"
        onClick={() => onChange(shiftMonthISO(month, 1))}
        className="rounded-lg p-1 text-slate-400 transition hover:bg-elevated hover:text-white"
        aria-label="Próximo mês"
      >
        <ChevronRight className="h-4 w-4" />
      </button>
    </div>
  );
}
