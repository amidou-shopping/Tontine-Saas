import type { FormEventHandler } from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import PasswordInput from '@/components/ui/PasswordInput';

function Formulaire({ onSubmit = vi.fn() }: { onSubmit?: FormEventHandler<HTMLFormElement> }) {
  return (
    <form onSubmit={onSubmit} aria-label="Connexion">
      <PasswordInput label="Mot de passe" autoComplete="current-password" defaultValue="" />
      <button type="submit">Se connecter</button>
    </form>
  );
}

describe('PasswordInput', () => {
  it('est masqué par défaut puis bascule avec le bouton', async () => {
    const utilisateur = userEvent.setup();
    render(<Formulaire />);

    const champ = screen.getByLabelText('Mot de passe');
    const bouton = screen.getByRole('button', { name: 'Afficher le mot de passe' });

    expect(champ).toHaveAttribute('type', 'password');
    expect(champ).toHaveAttribute('autocomplete', 'current-password');
    expect(bouton).toHaveAttribute('aria-pressed', 'false');

    await utilisateur.click(bouton);

    expect(champ).toHaveAttribute('type', 'text');
    expect(bouton).toHaveAccessibleName('Masquer le mot de passe');
    expect(bouton).toHaveAttribute('aria-pressed', 'true');

    await utilisateur.click(bouton);

    expect(champ).toHaveAttribute('type', 'password');
    expect(bouton).toHaveAccessibleName('Afficher le mot de passe');
    expect(bouton).toHaveAttribute('aria-pressed', 'false');
  });

  it('garde le focus et le curseur dans le champ après un clic sur l’œil', async () => {
    const utilisateur = userEvent.setup();
    render(<Formulaire />);

    const champ = screen.getByLabelText('Mot de passe');
    await utilisateur.click(champ);
    await utilisateur.type(champ, 'secret');

    await utilisateur.click(screen.getByRole('button', { name: 'Afficher le mot de passe' }));

    expect(champ).toHaveFocus();
    await utilisateur.type(champ, 'X');
    expect(champ).toHaveValue('secretX');
  });

  it('ne soumet pas le formulaire lors du clic sur l’œil', async () => {
    const utilisateur = userEvent.setup();
    const onSubmit = vi.fn<FormEventHandler<HTMLFormElement>>((evenement) => evenement.preventDefault());
    render(<Formulaire onSubmit={onSubmit} />);

    await utilisateur.click(screen.getByRole('button', { name: 'Afficher le mot de passe' }));

    expect(onSubmit).not.toHaveBeenCalled();
  });

  it('ne fait pas perdre le focus pendant une saisie continue', async () => {
    const utilisateur = userEvent.setup();
    render(<Formulaire />);

    const champ = screen.getByLabelText('Mot de passe');
    await utilisateur.click(champ);
    await utilisateur.type(champ, 'motdepasse');

    expect(champ).toHaveFocus();
    expect(champ).toHaveValue('motdepasse');
  });

  it('est utilisable au clavier avec Tab puis Entrée', async () => {
    const utilisateur = userEvent.setup();
    render(<Formulaire />);

    const champ = screen.getByLabelText('Mot de passe');
    const bouton = screen.getByRole('button', { name: 'Afficher le mot de passe' });

    await utilisateur.tab();
    expect(champ).toHaveFocus();

    await utilisateur.tab();
    expect(bouton).toHaveFocus();

    await utilisateur.keyboard('{Enter}');
    expect(champ).toHaveAttribute('type', 'text');
    expect(bouton).toHaveAttribute('aria-pressed', 'true');
  });

  it('est utilisable au clavier avec Espace', async () => {
    const utilisateur = userEvent.setup();
    render(<Formulaire />);

    const champ = screen.getByLabelText('Mot de passe');
    const bouton = screen.getByRole('button', { name: 'Afficher le mot de passe' });

    bouton.focus();
    await utilisateur.keyboard(' ');
    expect(champ).toHaveAttribute('type', 'text');

    await utilisateur.keyboard(' ');
    expect(champ).toHaveAttribute('type', 'password');
  });

  it('se remasque dès que le formulaire est soumis', async () => {
    const utilisateur = userEvent.setup();
    render(<Formulaire />);

    const champ = screen.getByLabelText('Mot de passe');
    await utilisateur.click(screen.getByRole('button', { name: 'Afficher le mot de passe' }));
    expect(champ).toHaveAttribute('type', 'text');

    fireEvent.submit(screen.getByRole('form', { name: 'Connexion' }));

    expect(champ).toHaveAttribute('type', 'password');
  });
});
