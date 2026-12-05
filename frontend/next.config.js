/** @type {import('next').NextConfig} */
// On retire les slashs finaux pour éviter les destinations en double slash
// (ex: http://localhost:8000//api/...) lorsque API_URL est mal renseignée.
const API_URL = (process.env.API_URL || 'http://localhost:8000').replace(/\/+$/, '');

const nextConfig = {
  // Évite que Turbopack remonte jusqu'au répertoire home pour trouver le lockfile
  // (avertissement « ignored package-lock.json » quand le projet est sous C:\Users\...).
  turbopack: {
    root: __dirname,
  },

  // Toutes les requêtes /api/* faites par le frontend (ex: fetch('/api/member/tontines'))
  // sont transparentement redirigées vers l'API Django. Django expose déjà ses
  // routes sous /api : on conserve donc ce préfixe dans la destination.
  // Le rewrite garde le navigateur sur localhost:3000, ce qui permet aux cookies
  // de session (SameSite=Lax) de fonctionner sans configuration CORS.
  async rewrites() {
    return [
      {
        source: '/api/:path*',
        destination: `${API_URL}/api/:path*`,
      },
    ];
  },
};

module.exports = nextConfig;
