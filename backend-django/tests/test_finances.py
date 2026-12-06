"""Équivalent pytest de `backend/test/finances.util.spec.ts`."""

from datetime import timedelta

import pytest

from apps.core.finances import (
    ParametresFinanciers,
    calculer_amende_retard,
    calculer_arriere,
    est_apres_delai_grace,
)
from apps.core.money import calculer_commission_cotisation
from apps.core.dates import minuit_utc
from datetime import datetime, timezone

PARAMETRES = ParametresFinanciers(
    taux_commission="0.03", taux_amende="0.10", delai_grace_heures=24
)


def test_echeance_plus_24h_est_encore_dans_le_delai_de_grace():
    echeance = datetime(2026, 1, 12, tzinfo=timezone.utc)
    assert est_apres_delai_grace(echeance, echeance + timedelta(hours=24), 24) is False


def test_une_seconde_de_plus_est_en_retard():
    echeance = datetime(2026, 1, 12, tzinfo=timezone.utc)
    assert (
        est_apres_delai_grace(
            echeance, echeance + timedelta(hours=24, milliseconds=1), 24
        )
        is True
    )


def test_aucune_amende_avant_l_expiration_du_delai():
    assert calculer_amende_retard(10000, 0.1, False) == 0


def test_amende_egale_au_pourcentage_arrondi_a_l_entier_inferieur():
    assert calculer_amende_retard(10000, 0.1, True) == 1000
    assert calculer_amende_retard(3333, 0.1, True) == 333


def test_l_amende_est_distincte_de_la_commission():
    assert calculer_amende_retard(10000, 0.1, True) == 1000
    assert calculer_commission_cotisation(10000, 0.03).montant_commission == 300


def test_arriere_retourne_cotisation_amende_et_date_d_echeance():
    debut = datetime(2026, 1, 5, tzinfo=timezone.utc)
    maintenant = minuit_utc(datetime(2026, 1, 20, tzinfo=timezone.utc))
    arriere = calculer_arriere(PARAMETRES, debut, 2, 10000, maintenant)

    assert arriere.cycle == 2
    assert arriere.date_echeance == datetime(2026, 1, 12, tzinfo=timezone.utc)
    assert arriere.cotisation_due == 10000
    assert arriere.amende == 1000
    assert arriere.montant_total == 11000


def test_rejette_un_delai_de_grace_invalide():
    echeance = datetime(2026, 1, 12, tzinfo=timezone.utc)
    with pytest.raises(ValueError, match="Délai de grâce invalide"):
        est_apres_delai_grace(echeance, echeance, -1)


def test_rejette_un_taux_d_amende_aberrant():
    with pytest.raises(ValueError, match="Taux d'amende invalide"):
        calculer_amende_retard(10000, 0.5, True)
