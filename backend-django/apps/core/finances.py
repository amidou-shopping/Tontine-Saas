"""Règles financières pures (port de `finances.util.ts`).

Aucun accès base ici : échéances hebdomadaires UTC, délai de grâce strict,
amende de retard égale à un pourcentage de la cotisation DUE (jamais de
commission sur l'amende) et montant total d'un arriéré.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from math import isfinite

from apps.core.dates import date_du_tour
from apps.core.money import _decimal, arrondi_fcfa

TAUX_MAX = _decimal("0.2")


@dataclass(frozen=True)
class ParametresFinanciers:
    taux_commission: object
    taux_amende: object
    delai_grace_heures: int


@dataclass(frozen=True)
class CalculArriere:
    cycle: int
    date_echeance: datetime
    cotisation_due: int
    amende: int
    montant_total: int


def est_apres_delai_grace(
    date_echeance: datetime, maintenant: datetime, delai_grace_heures: int
) -> bool:
    """Vrai strictement AU-DELÀ de `échéance + délai` (à +24 h : faux)."""
    if (
        isinstance(delai_grace_heures, bool)
        or not isinstance(delai_grace_heures, (int, float))
        or not isfinite(delai_grace_heures)
        or delai_grace_heures < 0
    ):
        raise ValueError("Délai de grâce invalide.")
    limite = date_echeance + timedelta(hours=delai_grace_heures)
    return maintenant > limite


def calculer_amende_retard(
    montant_cotisation_due: int, taux_amende, en_retard: bool
) -> int:
    """Amende = pourcentage arrondi à l'entier inférieur ; 0 avant le délai."""
    if not en_retard:
        return 0
    if (
        isinstance(montant_cotisation_due, bool)
        or not isinstance(montant_cotisation_due, int)
        or montant_cotisation_due <= 0
    ):
        raise ValueError("Montant de cotisation dû invalide.")
    try:
        taux = _decimal(taux_amende)
    except ValueError as exc:
        raise ValueError("Taux d'amende invalide.") from exc
    if taux < 0 or taux > TAUX_MAX:
        raise ValueError("Taux d'amende invalide.")
    return arrondi_fcfa(_decimal(montant_cotisation_due) * taux)


def calculer_arriere(
    parametres: ParametresFinanciers,
    date_debut: datetime,
    cycle_en_retard: int,
    montant_cotisation: int,
    maintenant: datetime | None = None,
) -> CalculArriere:
    """Détaille le montant à régler pour un tour impayé."""
    maintenant = maintenant or datetime.now(timezone.utc)
    date_echeance = date_du_tour(date_debut, cycle_en_retard)
    en_retard = est_apres_delai_grace(
        date_echeance, maintenant, parametres.delai_grace_heures
    )
    amende = calculer_amende_retard(
        montant_cotisation, parametres.taux_amende, en_retard
    )
    return CalculArriere(
        cycle=cycle_en_retard,
        date_echeance=date_echeance,
        cotisation_due=montant_cotisation,
        amende=amende,
        montant_total=montant_cotisation + amende,
    )
