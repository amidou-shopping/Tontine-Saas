"""Équivalent pytest de `backend/test/monetization.util.spec.ts`."""

import math

import pytest

from apps.core.money import (
    arrondi_fcfa,
    calculer_commission_cotisation,
    calculer_repartition_cagnotte,
)


def test_arrondit_toujours_a_l_entier_inferieur():
    assert arrondi_fcfa(99.99) == 99
    assert arrondi_fcfa(0.9) == 0
    assert arrondi_fcfa(100) == 100


def test_rejette_un_montant_negatif_ou_non_fini():
    with pytest.raises(ValueError, match="Montant FCFA invalide"):
        arrondi_fcfa(-1)
    with pytest.raises(ValueError, match="Montant FCFA invalide"):
        arrondi_fcfa(float("nan"))
    with pytest.raises(ValueError, match="Montant FCFA invalide"):
        arrondi_fcfa(float("inf"))


def test_applique_le_taux_configure_a_chaque_cotisation():
    resultat = calculer_commission_cotisation(10000, 0.03)
    assert resultat.montant_commission == 300
    assert resultat.montant_net == 9700


def test_arrondit_la_commission_a_l_entier_inferieur_jamais_au_plus_proche():
    resultat = calculer_commission_cotisation(3333, 0.03)
    assert resultat.montant_commission == 99
    assert resultat.montant_net == 3234


def test_ne_preleve_rien_a_la_distribution_avec_un_taux_nul():
    resultat = calculer_commission_cotisation(10000, 0)
    assert resultat.montant_commission == 0
    assert resultat.montant_net == 10000


def test_rejette_un_montant_nul_negatif_ou_non_entier():
    for montant in (0, -100, 100.5):
        with pytest.raises(ValueError, match="entier FCFA strictement positif"):
            calculer_commission_cotisation(montant, 0.03)


def test_rejette_un_taux_aberrant():
    with pytest.raises(ValueError, match="Taux de commission invalide"):
        calculer_commission_cotisation(10000, 0.5)


def test_calcule_la_cagnotte_nette_pour_quatre_cotisants():
    resultat = calculer_repartition_cagnotte(10000, 4, 0.03)
    assert resultat.montant_brut_total == 40000
    assert resultat.commission_totale == 1200
    assert resultat.montant_a_verser_au_gagnant == 38800


def test_additionne_les_arrondis_unitaires_coherent_avec_le_ledger():
    resultat = calculer_repartition_cagnotte(3333, 3, 0.03)
    assert resultat.commission_totale == 297
    assert resultat.montant_a_verser_au_gagnant == 9999 - 297


def test_rejette_un_nombre_de_cotisants_nul():
    with pytest.raises(ValueError, match="Aucun cotisant"):
        calculer_repartition_cagnotte(10000, 0, 0.03)


def test_rejette_un_taux_non_fini():
    with pytest.raises(ValueError, match="Taux de commission invalide"):
        calculer_commission_cotisation(10000, math.nan)
