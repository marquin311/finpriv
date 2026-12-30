import { createContext, useContext, useEffect, useState, type ReactNode } from 'react';

interface PrivacyContextValue {
  blurValues: boolean;
  toggleBlur: () => void;
}

const STORAGE_KEY = 'finpriv_blur_values';
const PrivacyContext = createContext<PrivacyContextValue | null>(null);

export function PrivacyProvider({ children }: { children: ReactNode }) {
  const [blurValues, setBlurValues] = useState<boolean>(() => {
    try {
      return localStorage.getItem(STORAGE_KEY) === 'true';
    } catch {
      return false;
    }
  });

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEY, String(blurValues));
    } catch {
      // ignore storage quota errors
    }
  }, [blurValues]);

  const toggleBlur = () => setBlurValues((prev) => !prev);

  return (
    <PrivacyContext.Provider value={{ blurValues, toggleBlur }}>
      {children}
    </PrivacyContext.Provider>
  );
}

export function usePrivacy() {
  const ctx = useContext(PrivacyContext);
  if (!ctx) throw new Error('usePrivacy must be used within PrivacyProvider');
  return ctx;
}
