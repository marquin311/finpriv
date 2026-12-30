import type { ReactNode } from 'react';
import { usePrivacy } from '../../contexts/PrivacyContext';

interface MarkdownMessageProps {
  content: string;
}

function renderInline(text: string, blurValues: boolean, keyPrefix: string): ReactNode[] {
  // Split bold (**...**), inline code (`...`), and BRL amounts (R$ 1.234,56)
  const tokenRegex = /(\*\*[^*]+\*\*|`[^`]+`|R\$\s?-?[\d.,]+%?)/g;
  const parts = text.split(tokenRegex);
  return parts.map((part, idx) => {
    const key = `${keyPrefix}-${idx}`;
    if (part.startsWith('**') && part.endsWith('**')) {
      return (
        <strong key={key} className="font-semibold text-white">
          {renderInline(part.slice(2, -2), blurValues, key)}
        </strong>
      );
    }
    if (part.startsWith('`') && part.endsWith('`')) {
      return (
        <code
          key={key}
          className="rounded bg-canvas px-1.5 py-0.5 font-mono text-[12px] text-emerald-300"
        >
          {part.slice(1, -1)}
        </code>
      );
    }
    if (/^R\$\s?-?[\d.,]+%?$/.test(part)) {
      return (
        <span
          key={key}
          className={`tabular-nums font-medium text-emerald-300 transition-all duration-200 ${
            blurValues ? 'blur-md select-none' : ''
          }`}
        >
          {part}
        </span>
      );
    }
    return part;
  });
}

export function MarkdownMessage({ content }: MarkdownMessageProps) {
  const { blurValues } = usePrivacy();
  const lines = content.replace(/\r\n/g, '\n').split('\n');
  const blocks: ReactNode[] = [];
  let i = 0;

  while (i < lines.length) {
    const raw = lines[i].trim();
    if (!raw) {
      i += 1;
      continue;
    }

    // Heading
    if (raw.startsWith('### ')) {
      blocks.push(
        <h4 key={`h-${i}`} className="mt-2.5 mb-1 text-xs font-semibold uppercase tracking-wider text-violet-300">
          {renderInline(raw.slice(4), blurValues, `h-${i}`)}
        </h4>
      );
      i += 1;
      continue;
    }
    if (raw.startsWith('## ')) {
      blocks.push(
        <h3 key={`h2-${i}`} className="mt-2.5 mb-1 text-sm font-semibold text-white">
          {renderInline(raw.slice(3), blurValues, `h2-${i}`)}
        </h3>
      );
      i += 1;
      continue;
    }

    // Unordered list block
    if (/^[-*•]\s+/.test(raw)) {
      const items: string[] = [];
      while (i < lines.length && /^[-*•]\s+/.test(lines[i].trim())) {
        items.push(lines[i].trim().replace(/^[-*•]\s+/, ''));
        i += 1;
      }
      blocks.push(
        <ul key={`ul-${i}`} className="my-2 space-y-1.5">
          {items.map((item, idx) => (
            <li key={idx} className="flex items-start gap-2.5 text-[13.5px] leading-relaxed text-slate-200">
              <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-400" />
              <span className="flex-1">{renderInline(item, blurValues, `li-${i}-${idx}`)}</span>
            </li>
          ))}
        </ul>
      );
      continue;
    }

    // Ordered list block
    if (/^\d+\.\s+/.test(raw)) {
      const items: { num: string; text: string }[] = [];
      while (i < lines.length && /^\d+\.\s+/.test(lines[i].trim())) {
        const m = lines[i].trim().match(/^(\d+)\.\s+(.*)$/);
        if (m) items.push({ num: m[1], text: m[2] });
        i += 1;
      }
      blocks.push(
        <ol key={`ol-${i}`} className="my-2 space-y-2">
          {items.map((item, idx) => (
            <li key={idx} className="flex items-start gap-2.5 text-[13.5px] leading-relaxed text-slate-200">
              <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-violet-500/20 text-[11px] font-semibold text-violet-300 ring-1 ring-violet-500/35">
                {item.num}
              </span>
              <span className="flex-1">{renderInline(item.text, blurValues, `oli-${i}-${idx}`)}</span>
            </li>
          ))}
        </ol>
      );
      continue;
    }

    // Regular paragraph
    blocks.push(
      <p key={`p-${i}`} className="my-1.5 text-[13.5px] leading-relaxed text-slate-200">
        {renderInline(raw, blurValues, `p-${i}`)}
      </p>
    );
    i += 1;
  }

  return <div className="space-y-0.5">{blocks}</div>;
}
