'use client';

import { useState, type FormEvent } from 'react';
import Link from 'next/link';
import { apiFetch, extraireMessageErreur } from '@/lib/api';
import AuthCard from '@/components/ui/AuthCard';
import Button from '@/components/ui/Button';
import Input from '@/components/ui/Input';

const MESSAGE_GENERIQUE =
  "Si un compte existe pour cette adresse, un e-mail vient d'être envoyé.";

export default function MotDePasseOubliePage() {
  const [email, setEmail] = useState('');
  const [envoye, setEnvoye] = useState(false);
  const [erreur, setErreur] = useState<string | null>(null);
  const [chargement, setChargement] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setErreur(null);
    setChargement(true);
    try {
      const res = await apiFetch('/api/auth/mot-de-passe-oublie', {
        method: 'POST',
        body: JSON.stringify({ email }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setErreur(
          extraireMessageErreur(data, "Impossible d'envoyer l'e-mail. Réessayez plus tard."),
        );
        return;
      }
      // Message identique quel que soit le compte (anti-énumération).
      setEnvoye(true);
    } catch (err) {
      console.error(err);
      setErreur("Impossible d'envoyer l'e-mail. Vérifiez votre connexion, puis réessayez.");
    } finally {
      setChargement(false);
    }
  }

  return (
    <AuthCard
      titre="Mot de passe oublié"
      description="Saisissez votre adresse email pour recevoir un lien de réinitialisation."
      lien={
        <>
          <Link href="/login" className="rounded-pill font-semibold text-ink underline focus-ring">
            Retour à la connexion
          </Link>
        </>
      }
    >
      {envoye ? (
        <div className="space-y-4">
          <p role="status" className="rounded-card border border-line bg-canvas p-4 text-body text-ink">
            {MESSAGE_GENERIQUE}
          </p>
          <p className="text-meta text-muted-canvas">
            Pensez aussi à vérifier vos courriers indésirables.
          </p>
        </div>
      ) : (
        <form onSubmit={handleSubmit} className="space-y-4">
          {erreur && (
            <div role="alert" className="rounded-card border border-danger bg-danger-surface p-4 text-meta text-danger">
              {erreur}
            </div>
          )}
          <Input
            label="Email"
            type="email"
            required
            autoComplete="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
          <Button type="submit" disabled={chargement} className="w-full">
            {chargement ? 'Envoi en cours...' : 'Recevoir le lien'}
          </Button>
        </form>
      )}
    </AuthCard>
  );
}
