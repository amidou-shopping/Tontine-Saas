import type { Metadata } from 'next';
import type { ReactNode } from 'react';

export const metadata: Metadata = {
  title: 'Mot de passe oublié',
  robots: { index: false, follow: false },
  referrer: 'no-referrer',
};

export default function MotDePasseOublieLayout({ children }: { children: ReactNode }) {
  return children;
}
