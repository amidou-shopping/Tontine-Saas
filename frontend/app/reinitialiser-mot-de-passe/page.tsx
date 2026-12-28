'use client';

import { useEffect, useState, type FormEvent } from 'react';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import { apiFetch, extraireMessageErreur } from '@/lib/api';
import AuthCard from '@/components/ui/AuthCard';
import Button from '@/components/ui/Button';
import PasswordInput from '@/components/ui/PasswordInput';

const MESSAGE_LIEN_INVALIDE = 'Lien invalide ou expiré. Refaites une demande.';

export default function ReinitialiserMotDePassePage() {
  const router = useRouter();
  const [uid, setUid] = useState<string | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [lienVerifie, setLienVerifie] = useState(false);
  const [nouveauMotDePasse, setNouveauMotDePasse] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [erreur, setErreur] = useState<string | null>(null);
  const [reussi, setReussi] = useState(false);
  const [chargement, setChargement] = useState(false);

  useEffect(() => {
    // Le lien contient le jeton dans la query string : on le retire dès l'arrivée
    // pour éviter qu'il soit copié, journalisé ou envoyé comme referrer.
    const params = new URLSearchParams(window.location.search);
    const uidLu = params.get('uid');
    const tokenLu = params.get('token');
    window.history.replaceState(null, '', window.location.pathname);
    setUid(uidLu);
    setToken(tokenLu);
    setLienVerifie(true);
  }, []);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setErreur(null);
    if (nouveauMotDePasse !== confirmation) {
      setErreur('Les deux mots de passe ne correspondent pas.');
      return;
    }
    setChargement(true);
    try {
      const res = await apiFetch('/api/auth/mot-de-passe-reinitialiser', {
        method: 'POST',
        body: JSON.stringify({ uid, token, newPassword: nouveauMotDePasse }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        const message = extraireMessageErreur(data, MESSAGE_LIEN_INVALIDE);
        setErreur(message);
        return;
      }
      setReussi(true);
    } catch (err) {
      console.error(err);
      setErreur('Réinitialisation impossible. Vérifiez votre connexion, puis réessayez.');
    } finally {
      setChargement(false);
    }
  }

  return (
    <AuthCard
      titre="Réinitialiser le mot de passe"
      description="Choisissez un nouveau mot de passe pour accéder à votre compte."
      lien={
        <>
          <Link href="/login" className="rounded-pill font-semibold text-ink underline focus-ring">
            Retour à la connexion
          </Link>
        </>
      }
    >
      {reussi ? (
        <div className="space-y-4">
          <p role="status" className="rounded-card border border-line bg-canvas p-4 text-body text-ink">
            Votre mot de passe a été réinitialisé.
          </p>
          <Button onClick={() => router.push('/login')} className="w-full">
            Aller à la connexion
          </Button>
        </div>
      ) : !lienVerifie ? (
        <p role="status" className="text-body text-muted-canvas">Vérification du lien...</p>
      ) : !uid || !token ? (
        <div role="alert" className="rounded-card border border-danger bg-danger-surface p-4 text-meta text-danger">
          {MESSAGE_LIEN_INVALIDE}
        </div>
      ) : (
        <form onSubmit={handleSubmit} className="space-y-4">
          {erreur && (
            <div role="alert" className="rounded-card border border-danger bg-danger-surface p-4 text-meta text-danger">
              {erreur}
            </div>
          )}
          <PasswordInput
            label="Nouveau mot de passe"
            required
            minLength={8}
            autoComplete="new-password"
            aide="8 caractères minimum."
            value={nouveauMotDePasse}
            onChange={(e) => setNouveauMotDePasse(e.target.value)}
          />
          <PasswordInput
            label="Confirmer le nouveau mot de passe"
            required
            minLength={8}
            autoComplete="new-password"
            value={confirmation}
            onChange={(e) => setConfirmation(e.target.value)}
          />
          <Button type="submit" disabled={chargement} className="w-full">
            {chargement ? 'Réinitialisation en cours...' : 'Réinitialiser mon mot de passe'}
          </Button>
        </form>
      )}
    </AuthCard>
  );
}
