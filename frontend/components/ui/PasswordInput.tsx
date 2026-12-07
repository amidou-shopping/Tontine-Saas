'use client';

import { forwardRef, useEffect, useId, useImperativeHandle, useRef, useState, type InputHTMLAttributes } from 'react';
import { Eye, EyeOff } from 'lucide-react';

interface PasswordInputProps extends Omit<InputHTMLAttributes<HTMLInputElement>, 'type'> {
  label: string;
  aide?: string;
  erreur?: string;
}

/**
 * Champ mot de passe avec bascule afficher/masquer.
 *
 * Défini au niveau du module : l'état `visible` survit aux frappes et ne fait
 * jamais perdre le focus. L'état n'est jamais persisté (ni stockage, ni URL).
 */
const PasswordInput = forwardRef<HTMLInputElement, PasswordInputProps>(function PasswordInput(
  { label, aide, erreur, className = '', id, ...props },
  ref,
) {
  const [visible, setVisible] = useState(false);
  const champInterne = useRef<HTMLInputElement>(null);
  const identifiantGenere = useId();
  const identifiant = id ?? identifiantGenere;
  const descriptionId = `${identifiant}-description`;
  const message = erreur ?? aide;

  useImperativeHandle(ref, () => champInterne.current as HTMLInputElement);

  // Le mot de passe redevient masqué dès que le formulaire est soumis ou
  // réinitialisé. Le démontage de la page remet aussi l'état à zéro.
  useEffect(() => {
    const formulaire = champInterne.current?.form;
    if (!formulaire) return;

    const masquer = () => setVisible(false);
    formulaire.addEventListener('submit', masquer);
    formulaire.addEventListener('reset', masquer);
    return () => {
      formulaire.removeEventListener('submit', masquer);
      formulaire.removeEventListener('reset', masquer);
    };
  }, []);

  return (
    <div>
      <label htmlFor={identifiant} className="block text-body font-medium text-ink">
        {label}
      </label>
      <div className="relative">
        <input
          ref={champInterne}
          id={identifiant}
          type={visible ? 'text' : 'password'}
          className={`mt-2 h-control w-full rounded-control border bg-surface pl-4 pr-control text-body text-ink placeholder:text-muted focus-ring ${
            erreur ? 'border-danger' : 'border-line-strong'
          } ${className}`}
          aria-invalid={erreur ? true : undefined}
          aria-describedby={message ? descriptionId : undefined}
          {...props}
        />
        <button
          type="button"
          onClick={(evenement) => {
            setVisible((valeur) => !valeur);
            // Clic souris/tactile : on garde le curseur dans le champ.
            // Activation clavier : le focus reste sur le bouton (Espace/Entrée).
            if (evenement.detail > 0) {
              champInterne.current?.focus();
            }
          }}
          onMouseDown={(evenement) => evenement.preventDefault()}
          aria-label={visible ? 'Masquer le mot de passe' : 'Afficher le mot de passe'}
          aria-pressed={visible}
          aria-controls={identifiant}
          className="absolute right-1 top-1/2 flex h-touch w-touch -translate-y-1/2 items-center justify-center rounded-pill text-muted hover:text-ink focus-ring"
        >
          {visible ? (
            <EyeOff className="h-icon w-icon" aria-hidden="true" />
          ) : (
            <Eye className="h-icon w-icon" aria-hidden="true" />
          )}
        </button>
      </div>
      {message && (
        <p
          id={descriptionId}
          className={`mt-2 text-meta ${erreur ? 'text-danger' : 'text-muted-canvas'}`}
        >
          {message}
        </p>
      )}
    </div>
  );
});

export default PasswordInput;
