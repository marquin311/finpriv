import { formatBRL } from '../../api/client';
import { usePrivacy } from '../../contexts/PrivacyContext';

interface MoneyValueProps {
  value: number;
  className?: string;
  showSign?: boolean;
  prefix?: string;
}

export function MoneyValue({ value, className = '', showSign = false, prefix = '' }: MoneyValueProps) {
  const { blurValues } = usePrivacy();
  const formatted = formatBRL(Math.abs(value));
  const sign = value < 0 ? '-' : showSign && value > 0 ? '+' : '';

  return (
    <span
      className={`tabular-nums transition-all duration-200 ${
        blurValues ? 'blur-md select-none' : ''
      } ${className}`}
    >
      {prefix}
      {sign}
      {formatted}
    </span>
  );
}
