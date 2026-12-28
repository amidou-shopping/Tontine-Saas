import type { Metadata } from 'next';
import type { ReactNode } from 'react';

export const metadata: Metadata = {
  title: 'Réinitialiser le mot de passe',
  robots: { index: false, follow: false },
  referrer: 'no-referrer',
};

export default function ReinitialiserMotDePasseLayout({ children }: { children: ReactNode }) {
  return children;
}
