import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import ReinitialiserMotDePassePage from '@/app/reinitialiser-mot-de-passe/page';

const apiFetchMock = vi.fn();
const extraireMessageErreurMock = vi.fn((_payload: unknown, fallback: string) => fallback);
const pushMock = vi.fn();

vi.mock('@/lib/api', () => ({
  apiFetch: (...args: unknown[]) => apiFetchMock(...args),
  extraireMessageErreur: (payload: unknown, fallback: string) =>
    extraireMessageErreurMock(payload, fallback),
}));

vi.mock('next/navigation', () => ({
  useRouter: () => ({ push: pushMock }),
}));

describe('Page réinitialisation du mot de passe', () => {
  beforeEach(() => {
    apiFetchMock.mockReset();
    extraireMessageErreurMock.mockClear();
    pushMock.mockClear();
    window.history.replaceState(null, '', '/reinitialiser-mot-de-passe?uid=uid-1&token=jeton-1');
  });

  it('retire uid/token de l’URL et réinitialise le mot de passe', async () => {
    const utilisateur = userEvent.setup();
    apiFetchMock.mockResolvedValue({
      ok: true,
      json: async () => ({ message: 'Votre mot de passe a été réinitialisé.' }),
    });

    render(<ReinitialiserMotDePassePage />);

    // useEffect a purgé la query string
    await waitFor(() => expect(window.location.search).toBe(''));

    await utilisateur.type(screen.getByLabelText('Nouveau mot de passe'), 'NouveauMotDePasse123!');
    await utilisateur.type(screen.getByLabelText('Confirmer le nouveau mot de passe'), 'NouveauMotDePasse123!');
    await utilisateur.click(screen.getByRole('button', { name: 'Réinitialiser mon mot de passe' }));

    await waitFor(() => {
      expect(apiFetchMock).toHaveBeenCalledWith('/api/auth/mot-de-passe-reinitialiser', {
        method: 'POST',
        body: JSON.stringify({
          uid: 'uid-1',
          token: 'jeton-1',
          newPassword: 'NouveauMotDePasse123!',
        }),
      });
    });
    expect(await screen.findByText('Votre mot de passe a été réinitialisé.')).toBeInTheDocument();
  });

  it('refuse la confirmation différente sans appeler l’API', async () => {
    window.history.replaceState(null, '', '/reinitialiser-mot-de-passe?uid=uid-1&token=jeton-1');
    const utilisateur = userEvent.setup();

    render(<ReinitialiserMotDePassePage />);

    await utilisateur.type(screen.getByLabelText('Nouveau mot de passe'), 'NouveauMotDePasse123!');
    await utilisateur.type(screen.getByLabelText('Confirmer le nouveau mot de passe'), 'AutreMotDePasse123!');
    await utilisateur.click(screen.getByRole('button', { name: 'Réinitialiser mon mot de passe' }));

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Les deux mots de passe ne correspondent pas.',
    );
    expect(apiFetchMock).not.toHaveBeenCalled();
  });

  it('affiche le message d’erreur unique pour un lien invalide', async () => {
    window.history.replaceState(null, '', '/reinitialiser-mot-de-passe');
    render(<ReinitialiserMotDePassePage />);
    expect(
      await screen.findByText('Lien invalide ou expiré. Refaites une demande.'),
    ).toBeInTheDocument();
    expect(apiFetchMock).not.toHaveBeenCalled();
  });
});
