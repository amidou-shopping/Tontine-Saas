'use client';

import { useState, type FormEvent } from 'react';
import { apiFetch, extraireMessageErreur, getCurrentUser } from '@/lib/api';
import Button from '@/components/ui/Button';
import Card from '@/components/ui/Card';
import Input from '@/components/ui/Input';
import PasswordInput from '@/components/ui/PasswordInput';

interface UtilisateurLocal {
  role?: string;
}

interface Props {
  onSucces: (message: string) => void;
}

export default function ChangerMotDePasseSection({ onSucces }: Props) {
  const utilisateur = getCurrentUser<UtilisateurLocal>();
  const estSuperAdmin = utilisateur?.role === 'SUPER_ADMIN';
  const [form, setForm] = useState({
    currentPassword: '',
    newPassword: '',
    confirmation: '',
    codeTotp: '',
  });
  const [enCours, setEnCours] = useState(false);
  const [erreur, setErreur] = useState<string | null>(null);

  function update(champ: keyof typeof form, valeur: string) {
    setForm((f) => ({ ...f, [champ]: valeur }));
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setErreur(null);
    if (form.newPassword !== form.confirmation) {
      setErreur('Les deux mots de passe ne correspondent pas.');
      return;
    }
    setEnCours(true);
    try {
      const res = await apiFetch('/api/auth/mot-de-passe-changer', {
        method: 'POST',
        body: JSON.stringify({
          currentPassword: form.currentPassword,
          newPassword: form.newPassword,
          ...(estSuperAdmin && form.codeTotp ? { codeTotp: form.codeTotp } : {}),
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setErreur(
          extraireMessageErreur(data, 'Impossible de modifier votre mot de passe. Réessayez.'),
        );
        return;
      }
      setForm({ currentPassword: '', newPassword: '', confirmation: '', codeTotp: '' });
      onSucces(extraireMessageErreur(data, 'Votre mot de passe a été modifié.'));
    } catch (err) {
      console.error(err);
      setErreur('Modification impossible. Vérifiez votre connexion, puis réessayez.');
    } finally {
      setEnCours(false);
    }
  }

  return (
    <Card className="p-5">
      <h2 className="font-display text-section font-semibold text-ink">
        Changer mon mot de passe
      </h2>
      <p className="mt-1 text-body text-muted-canvas">
        Votre session actuelle reste ouverte ; les autres sessions seront déconnectées.
      </p>
      <form onSubmit={handleSubmit} className="mt-4 space-y-4">
        {erreur && (
          <div role="alert" className="rounded-card border border-danger bg-danger-surface p-4 text-meta text-danger">
            {erreur}
          </div>
        )}
        <PasswordInput
          label="Mot de passe actuel"
          required
          autoComplete="current-password"
          value={form.currentPassword}
          onChange={(e) => update('currentPassword', e.target.value)}
        />
        <PasswordInput
          label="Nouveau mot de passe"
          required
          minLength={8}
          autoComplete="new-password"
          aide="8 caractères minimum, différent du mot de passe actuel."
          value={form.newPassword}
          onChange={(e) => update('newPassword', e.target.value)}
        />
        <PasswordInput
          label="Confirmer le nouveau mot de passe"
          required
          minLength={8}
          autoComplete="new-password"
          value={form.confirmation}
          onChange={(e) => update('confirmation', e.target.value)}
        />
        {estSuperAdmin && (
          <Input
            label="Code de vérification 2FA"
            type="text"
            inputMode="numeric"
            pattern="[0-9]{6}"
            maxLength={6}
            required
            autoComplete="one-time-code"
            aide="Code à 6 chiffres de votre application d'authentification."
            value={form.codeTotp}
            onChange={(e) => update('codeTotp', e.target.value.replace(/\D/g, ''))}
          />
        )}
        <Button type="submit" disabled={enCours}>
          {enCours ? 'Modification en cours...' : 'Modifier mon mot de passe'}
        </Button>
      </form>
    </Card>
  );
}
