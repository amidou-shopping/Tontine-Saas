import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import MotDePasseOubliePage from '@/app/mot-de-passe-oublie/page';

const apiFetchMock = vi.fn();
const extraireMessageErreurMock = vi.fn((_payload: unknown, fallback: string) => fallback);

vi.mock('@/lib/api', () => ({
  apiFetch: (...args: unknown[]) => apiFetchMock(...args),
  extraireMessageErreur: (payload: unknown, fallback: string) =>
    extraireMessageErreurMock(payload, fallback),
}));

describe('Page mot de passe oublié', () => {
  beforeEach(() => {
    apiFetchMock.mockReset();
    extraireMessageErreurMock.mockClear();
  });

  it('envoie la demande et affiche le message générique', async () => {
    const utilisateur = userEvent.setup();
    apiFetchMock.mockResolvedValue({
      ok: true,
      json: async () => ({
        message: "Si un compte existe pour cette adresse, un e-mail vient d'être envoyé.",
      }),
    });

    render(<MotDePasseOubliePage />);

    await utilisateur.type(screen.getByLabelText('Email'), 'personne@example.com');
    await utilisateur.click(screen.getByRole('button', { name: 'Recevoir le lien' }));

    await waitFor(() => {
      expect(apiFetchMock).toHaveBeenCalledWith('/api/auth/mot-de-passe-oublie', {
        method: 'POST',
        body: JSON.stringify({ email: 'personne@example.com' }),
      });
    });

    expect(
      screen.getByText("Si un compte existe pour cette adresse, un e-mail vient d'être envoyé."),
    ).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Retour à la connexion' })).toHaveAttribute(
      'href',
      '/login',
    );
  });

  it("affiche une erreur en cas d'échec réseau/API", async () => {
    const utilisateur = userEvent.setup();
    apiFetchMock.mockResolvedValue({
      ok: false,
      json: async () => ({ message: 'Trop de tentatives. Réessayez plus tard.' }),
    });
    extraireMessageErreurMock.mockReturnValueOnce('Trop de tentatives. Réessayez plus tard.');

    render(<MotDePasseOubliePage />);

    await utilisateur.type(screen.getByLabelText('Email'), 'personne@example.com');
    await utilisateur.click(screen.getByRole('button', { name: 'Recevoir le lien' }));

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Trop de tentatives. Réessayez plus tard.',
    );
  });
});
