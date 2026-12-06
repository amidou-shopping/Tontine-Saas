"""Calculs de dates 100 % UTC (aucun fuseau local, aucun DST).

Portage direct de `backend/src/common/dates.util.ts` :

- `prochain_jour(depuis, jour)` : première occurrence de `jour` à partir de
  `depuis` (inclusive si `depuis` est déjà ce jour), à minuit UTC ;
- `date_du_tour(date_debut, tour)` : `date_debut + (tour - 1) * 7 jours`.
"""

from datetime import datetime, timedelta, timezone

_UN_JOUR = timedelta(days=1)

# weekday() Python : 0 = lundi, 6 = dimanche.
_NUMERO_JOUR = {
    "LUNDI": 0,
    "MARDI": 1,
    "MERCREDI": 2,
    "JEUDI": 3,
    "VENDREDI": 4,
    "SAMEDI": 5,
    "DIMANCHE": 6,
}

_LIBELLE_JOUR = {
    "LUNDI": "lundi",
    "MARDI": "mardi",
    "MERCREDI": "mercredi",
    "JEUDI": "jeudi",
    "VENDREDI": "vendredi",
    "SAMEDI": "samedi",
    "DIMANCHE": "dimanche",
}


def minuit_utc(date: datetime) -> datetime:
    """Minuit UTC du jour de `date`."""
    if date.tzinfo is None:
        date = date.replace(tzinfo=timezone.utc)
    return date.astimezone(timezone.utc).replace(
        hour=0, minute=0, second=0, microsecond=0
    )


def demain_utc(maintenant: datetime | None = None) -> datetime:
    """Demain à minuit UTC (référence utilisée au démarrage d'une tontine)."""
    maintenant = maintenant or datetime.now(timezone.utc)
    return minuit_utc(maintenant + _UN_JOUR)


def prochain_jour(depuis: datetime, jour: str) -> datetime:
    """Première date (minuit UTC) correspondant à `jour` à partir de `depuis`."""
    cible = _NUMERO_JOUR.get(str(jour))
    if cible is None:
        raise ValueError("Jour de semaine invalide.")
    debut = minuit_utc(depuis)
    ecart = (cible - debut.weekday()) % 7
    return debut + timedelta(days=ecart)


def date_du_tour(date_debut: datetime, tour: int) -> datetime:
    """Échéance du tour N : `date_debut + (N - 1) semaines`, en UTC."""
    if not isinstance(tour, int) or isinstance(tour, bool) or tour < 1:
        raise ValueError("Numéro de tour invalide.")
    return date_debut + timedelta(days=(tour - 1) * 7)


def semaine_suivante(date: datetime) -> datetime:
    """Ajoute exactement une semaine (UTC)."""
    return date + timedelta(days=7)


def libelle_jour(jour: str) -> str:
    """Libellé français du jour (pour les formulaires et notifications)."""
    libelle = _LIBELLE_JOUR.get(str(jour))
    if libelle is None:
        raise ValueError("Jour de semaine invalide.")
    return libelle
