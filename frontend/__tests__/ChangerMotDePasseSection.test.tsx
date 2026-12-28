import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import ChangerMotDePasseSection from '@/components/ChangerMotDePasseSection';

const apiFetchMock = vi.fn();
const extraireMessageErreurMock = vi.fn((_payload: unknown, fallback: string) => fallback);
const onSuccesMock = vi.fn();
const getCurrentUserMock = vi.fn(() => ({ role: 'MEMBER' }));

vi.mock('@/lib/api', () => ({
  apiFetch: (...args: unknown[]) => apiFetchMock(...args),
  extraireMessageErreur: (payload: unknown, fallback: string) =>
    extraireMessageErreurMock(payload, fallback),
  getCurrentUser: () => getCurrentUserMock(),
}));

describe('ChangerMotDePasseSection', () => {
  beforeEach(() => {
    apiFetchMock.mockReset();
    extraireMessageErreurMock.mockClear();
    onSuccesMock.mockClear();
    getCurrentUserMock.mockReturnValue({ role: 'MEMBER' });
  });

  it('utilise PasswordInput et change le mot de passe', async () => {
    const utilisateur = userEvent.setup();
    apiFetchMock.mockResolvedValue({
      ok: true,
      json: async () => ({ message: 'Votre mot de passe a été modifié.' }),
    });

    render(<ChangerMotDePasseSection onSucces={onSuccesMock} />);

    await utilisateur.type(screen.getByLabelText('Mot de passe actuel'), 'MotDePasse123!');
    await utilisateur.type(screen.getByLabelText('Nouveau mot de passe'), 'AutreMotDePasse123!');
    await utilisateur.type(screen.getByLabelText('Confirmer le nouveau mot de passe'), 'AutreMotDePasse123!');
    await utilisateur.click(screen.getByRole('button', { name: 'Modifier mon mot de passe' }));

    await waitFor(() => {
      expect(apiFetchMock).toHaveBeenCalledWith('/api/auth/mot-de-passe-changer', {
        method: 'POST',
        body: JSON.stringify({
          currentPassword: 'MotDePasse123!',
          newPassword: 'AutreMotDePasse123!',
        }),
      });
    });
    expect(onSuccesMock).toHaveBeenCalledWith('Votre mot de passe a été modifié.');
  });

  it('demande le code 2FA pour un SUPER_ADMIN', async () => {
    getCurrentUserMock.mockReturnValue({ role: 'SUPER_ADMIN' });
    const utilisateur = userEvent.setup();
    apiFetchMock.mockResolvedValue({
      ok: true,
      json: async () => ({ message: 'Votre mot de passe a été modifié.' }),
    });

    render(<ChangerMotDePasseSection onSucces={onSuccesMock} />);

    expect(screen.getByLabelText('Code de vérification 2FA')).toBeInTheDocument();
    await utilisateur.type(screen.getByLabelText('Mot de passe actuel'), 'MotDePasse123!');
    await utilisateur.type(screen.getByLabelText('Nouveau mot de passe'), 'AutreMotDePasse123!');
    await utilisateur.type(screen.getByLabelText('Confirmer le nouveau mot de passe'), 'AutreMotDePasse123!');
    await utilisateur.type(screen.getByLabelText('Code de vérification 2FA'), '123456');
    await utilisateur.click(screen.getByRole('button', { name: 'Modifier mon mot de passe' }));

    await waitFor(() => {
      expect(apiFetchMock).toHaveBeenCalledWith('/api/auth/mot-de-passe-changer', {
        method: 'POST',
        body: JSON.stringify({
          currentPassword: 'MotDePasse123!',
          newPassword: 'AutreMotDePasse123!',
          codeTotp: '123456',
        }),
      });
    });
  });

  it('refuse une confirmation différente', async () => {
    const utilisateur = userEvent.setup();
    render(<ChangerMotDePasseSection onSucces={onSuccesMock} />);

    await utilisateur.type(screen.getByLabelText('Mot de passe actuel'), 'MotDePasse123!');
    await utilisateur.type(screen.getByLabelText('Nouveau mot de passe'), 'AutreMotDePasse123!');
    await utilisateur.type(screen.getByLabelText('Confirmer le nouveau mot de passe'), 'Different123!');
    await utilisateur.click(screen.getByRole('button', { name: 'Modifier mon mot de passe' }));

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Les deux mots de passe ne correspondent pas.',
    );
    expect(apiFetchMock).not.toHaveBeenCalled();
  });
});
