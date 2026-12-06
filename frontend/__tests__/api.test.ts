import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { apiFetch, clearSession, getToken, setSession } from '@/lib/api';

/** Réponse minimale : seul `status` est lu par apiFetch. */
function reponse(status: number) {
  return { status } as Response;
}

function effacerCookieCsrf() {
  document.cookie = 'csrftoken=; Max-Age=0; path=/';
}

/**
 * Node expose un `localStorage` expérimental sans méthodes selon la version.
 * On installe un stockage conforme à l'interface Storage pour tester api.ts.
 */
function creerStockage(): Storage {
  const donnees = new Map<string, string>();
  return {
    get length() {
      return donnees.size;
    },
    clear: () => donnees.clear(),
    getItem: (cle) => donnees.get(cle) ?? null,
    key: (index) => Array.from(donnees.keys())[index] ?? null,
    removeItem: (cle) => {
      donnees.delete(cle);
    },
    setItem: (cle, valeur) => {
      donnees.set(cle, String(valeur));
    },
  };
}

describe('session Django et CSRF', () => {
  beforeEach(() => {
    vi.stubGlobal('localStorage', creerStockage());
    effacerCookieCsrf();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('setSession purge le JWT et pose un marqueur de session', () => {
    localStorage.setItem('accessToken', 'ancien-jwt');

    setSession(null, { role: 'MEMBER' });

    expect(localStorage.getItem('accessToken')).toBeNull();
    expect(JSON.parse(localStorage.getItem('user') ?? '{}')).toEqual({ role: 'MEMBER' });
    expect(getToken()).toBe('session');
  });

  it('apiFetch envoie le cookie de session et le jeton CSRF sur une écriture', async () => {
    document.cookie = 'csrftoken=jeton-csrf';
    const fetchMock = vi.fn().mockResolvedValue(reponse(200));
    vi.stubGlobal('fetch', fetchMock);

    await apiFetch('/api/member/profil', { method: 'PATCH', body: '{}' });

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe('/api/member/profil');
    expect(init.credentials).toBe('include');
    expect(init.headers['X-CSRFToken']).toBe('jeton-csrf');
  });

  it('apiFetch ne demande pas de jeton CSRF sur une lecture', async () => {
    const fetchMock = vi.fn().mockResolvedValue(reponse(200));
    vi.stubGlobal('fetch', fetchMock);

    await apiFetch('/api/member/tontines');

    const [, init] = fetchMock.mock.calls[0];
    expect(init.credentials).toBe('include');
    expect(init.headers['X-CSRFToken']).toBeUndefined();
  });

  it('récupère le cookie CSRF via /api/auth/csrf quand il manque', async () => {
    const fetchMock = vi
      .fn()
      .mockImplementationOnce(async () => {
        document.cookie = 'csrftoken=jeton-recupere';
        return reponse(200);
      })
      .mockResolvedValueOnce(reponse(201));
    vi.stubGlobal('fetch', fetchMock);

    await apiFetch('/api/tontines', { method: 'POST', body: '{}' });

    expect(fetchMock.mock.calls[0][0]).toBe('/api/auth/csrf');
    expect(fetchMock.mock.calls[0][1].credentials).toBe('include');
    expect(fetchMock.mock.calls[1][1].headers['X-CSRFToken']).toBe('jeton-recupere');
  });

  it('clearSession vide le stockage local et invalide la session côté serveur', async () => {
    setSession(null, { role: 'MEMBER' });
    document.cookie = 'csrftoken=jeton-csrf';
    const fetchMock = vi.fn().mockResolvedValue(reponse(200));
    vi.stubGlobal('fetch', fetchMock);

    await clearSession();

    expect(localStorage.getItem('user')).toBeNull();
    expect(localStorage.getItem('accessToken')).toBeNull();
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/auth/logout',
      expect.objectContaining({ method: 'POST', credentials: 'include' }),
    );
  });
});
