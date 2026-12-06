"""Calculs financiers en FCFA entiers (port de `monetization.util.ts`).

RÈGLE D'ARRONDI UNIQUE : toute commission et toute amende est arrondie à
l'entier inférieur, par cotisation. Aucun montant flottant n'est jamais écrit
en base : les décimales servent uniquement au calcul, puis sont tronquées.
"""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_FLOOR

TAUX_MAX = Decimal("0.2")


@dataclass(frozen=True)
class ResultatCommission:
    montant_brut: int
    taux_commission: Decimal
    montant_commission: int
    montant_net: int


@dataclass(frozen=True)
class ResultatCagnotte:
    nombre_cotisants: int
    montant_brut_total: int
    commission_totale: int
    montant_a_verser_au_gagnant: int


def _decimal(valeur) -> Decimal:
    """Convertit un nombre en Decimal sans bruit binaire."""
    if isinstance(valeur, bool) or not isinstance(valeur, (int, float, Decimal, str)):
        raise ValueError("Montant FCFA invalide.")
    try:
        resultat = Decimal(str(valeur))
    except InvalidOperation as exc:
        raise ValueError("Montant FCFA invalide.") from exc
    if not resultat.is_finite():
        raise ValueError("Montant FCFA invalide.")
    return resultat


def arrondi_fcfa(montant) -> int:
    """Arrondit à l'entier inférieur ; refuse un montant négatif ou non fini."""
    valeur = _decimal(montant)
    if valeur < 0:
        raise ValueError("Montant FCFA invalide.")
    return int(valeur.to_integral_value(rounding=ROUND_FLOOR))


def calculer_commission_cotisation(
    montant_brut: int, taux_commission
) -> ResultatCommission:
    """Calcule la commission prélevée sur UNE cotisation individuelle."""
    if isinstance(montant_brut, bool) or not isinstance(montant_brut, int):
        raise ValueError(
            "Le montant de la cotisation doit être un entier FCFA strictement positif."
        )
    if montant_brut <= 0:
        raise ValueError(
            "Le montant de la cotisation doit être un entier FCFA strictement positif."
        )

    try:
        taux = _decimal(taux_commission)
    except ValueError as exc:
        raise ValueError("Taux de commission invalide.") from exc
    if taux < 0 or taux > TAUX_MAX:
        raise ValueError("Taux de commission invalide.")

    commission = arrondi_fcfa(Decimal(montant_brut) * taux)
    return ResultatCommission(
        montant_brut=montant_brut,
        taux_commission=taux,
        montant_commission=commission,
        montant_net=montant_brut - commission,
    )


def calculer_repartition_cagnotte(
    montant_cotisation_unitaire: int, nombre_cotisants: int, taux_commission
) -> ResultatCagnotte:
    """Cagnotte d'un cycle : somme des arrondis unitaires (jamais d'arrondi global)."""
    if not isinstance(nombre_cotisants, int) or isinstance(nombre_cotisants, bool):
        raise ValueError("Aucun cotisant : impossible de calculer la cagnotte.")
    if nombre_cotisants <= 0:
        raise ValueError("Aucun cotisant : impossible de calculer la cagnotte.")

    commission_unitaire = calculer_commission_cotisation(
        montant_cotisation_unitaire, taux_commission
    ).montant_commission
    brut_total = montant_cotisation_unitaire * nombre_cotisants
    commission_totale = commission_unitaire * nombre_cotisants
    return ResultatCagnotte(
        nombre_cotisants=nombre_cotisants,
        montant_brut_total=brut_total,
        commission_totale=commission_totale,
        montant_a_verser_au_gagnant=brut_total - commission_totale,
    )
