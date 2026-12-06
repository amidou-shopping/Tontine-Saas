"""Parité de `test/super-admins.spec.ts` : gouvernance verrouillée."""

import concurrent.futures
import json
import uuid

import pytest
from django.db import connections
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.accounts.models import Role, User
from apps.accounts.services.backoffice import (
    bloquer_utilisateur,
    debloquer_utilisateur,
)
from apps.accounts.services.super_admins import (
    creer_super_admin_depuis_seed_ou_cli,
    lire_nombre_max_super_admins,
    peut_seeder_compte_demo,
    verifier_gestion_super_admin,
)
from apps.audit.models import AuditLog
from apps.core.api_errors import Conflit


def _creer_super_admin(creer_utilisateur, est_principal=False, origine="SEED"):
    utilisateur = creer_utilisateur()
    return creer_super_admin_depuis_seed_ou_cli(
        utilisateur.pk,
        est_principal=est_principal,
        origine=origine,
    )


def test_compte_demo_jamais_cree_hors_developpement():
    assert peut_seeder_compte_demo("development") is True
    assert peut_seeder_compte_demo(None) is True
    assert peut_seeder_compte_demo("production") is False
    assert peut_seeder_compte_demo("staging") is False


@pytest.mark.django_db
def test_aucune_fonction_de_promotion_api():
    import apps.accounts.services.super_admins as module

    assert not hasattr(module, "promouvoir_super_admin")
    assert not hasattr(module, "retrograder_super_admin")
    assert not hasattr(module, "supprimer_super_admin")


@pytest.mark.django_db
def test_blocage_ne_change_jamais_le_role(creer_utilisateur):
    acteur = _creer_super_admin(creer_utilisateur)
    cible = creer_utilisateur()

    bloquer_utilisateur(acteur_id=acteur.pk, cible_id=cible.pk)

    cible.refresh_from_db()
    assert cible.role == Role.MEMBER
    assert cible.est_principal is False
    assert cible.is_blocked is True


@pytest.mark.django_db
def test_designe_le_principal_et_trace_l_action(creer_utilisateur):
    principal = _creer_super_admin(creer_utilisateur, est_principal=True)

    assert principal.role == Role.SUPER_ADMIN
    assert principal.est_principal is True

    audit = AuditLog.objects.get(
        action="SUPER_ADMIN_PRINCIPAL_DESIGNE", cible=str(principal.pk)
    )
    assert audit.acteur_id == "SEED"
    details = json.loads(audit.details)
    assert details["origine"] == "SEED"
    assert details["estPrincipal"] is True

    encore = creer_super_admin_depuis_seed_ou_cli(
        principal.pk, est_principal=True, origine="SEED"
    )
    assert encore.pk == principal.pk
    assert (
        AuditLog.objects.filter(cible=str(principal.pk)).count() == 1
    ), "La désignation idempotente ne doit pas dupliquer l'audit."


@pytest.mark.django_db
def test_refuse_la_quatrieme_creation_au_plafond_de_trois(creer_utilisateur):
    _creer_super_admin(creer_utilisateur, est_principal=True)
    _creer_super_admin(creer_utilisateur)
    _creer_super_admin(creer_utilisateur)
    candidat = creer_utilisateur()

    with pytest.raises(Conflit, match="Plafond de 3 SUPER_ADMIN atteint"):
        creer_super_admin_depuis_seed_ou_cli(candidat.pk, origine="CLI")

    candidat.refresh_from_db()
    assert candidat.role == Role.MEMBER
    assert candidat.est_principal is False


@pytest.mark.django_db(transaction=True)
def test_serialise_deux_creations_concurrentes(creer_utilisateur):
    _creer_super_admin(creer_utilisateur, est_principal=True)
    _creer_super_admin(creer_utilisateur)
    candidats = [creer_utilisateur(), creer_utilisateur()]

    def tenter(candidat_id):
        try:
            creer_super_admin_depuis_seed_ou_cli(candidat_id, origine="SEED")
            return "ok"
        except Conflit as exc:
            return exc
        finally:
            connections.close_all()

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executeur:
        resultats = list(executeur.map(tenter, [c.pk for c in candidats]))

    assert resultats.count("ok") == 1
    echecs = [r for r in resultats if r != "ok"]
    assert len(echecs) == 1
    assert "Plafond de 3" in str(echecs[0])
    assert (
        User.objects.filter(
            pk__in=[c.pk for c in candidats], role=Role.SUPER_ADMIN
        ).count()
        == 1
    )


@pytest.mark.django_db
def test_respecte_max_super_admins_et_refuse_un_second_principal(
    creer_utilisateur, monkeypatch
):
    monkeypatch.setenv("MAX_SUPER_ADMINS", "1")
    assert lire_nombre_max_super_admins() == 1
    _creer_super_admin(creer_utilisateur, est_principal=True)
    candidat = creer_utilisateur()

    with pytest.raises(Conflit, match="Plafond de 1 SUPER_ADMIN atteint"):
        creer_super_admin_depuis_seed_ou_cli(candidat.pk, origine="CLI")

    monkeypatch.delenv("MAX_SUPER_ADMINS")
    with pytest.raises(Conflit, match="principal est déjà"):
        creer_super_admin_depuis_seed_ou_cli(
            candidat.pk, est_principal=True, origine="CLI"
        )


@pytest.mark.django_db
def test_max_super_admins_invalide_est_refuse(creer_utilisateur, monkeypatch):
    monkeypatch.setenv("MAX_SUPER_ADMINS", "0")
    candidat = creer_utilisateur()

    with pytest.raises(ValidationError, match="entier supérieur à 0"):
        creer_super_admin_depuis_seed_ou_cli(candidat.pk, origine="SEED")


@pytest.mark.django_db
def test_origine_invalide_refusee(creer_utilisateur):
    candidat = creer_utilisateur()

    with pytest.raises(ValidationError, match="Origine"):
        creer_super_admin_depuis_seed_ou_cli(candidat.pk, origine="API")


@pytest.mark.django_db
def test_utilisateur_inconnu(creer_utilisateur):
    with pytest.raises(NotFound, match="Utilisateur introuvable"):
        creer_super_admin_depuis_seed_ou_cli(uuid.uuid4(), origine="SEED")


@pytest.mark.django_db
def test_interdit_a_un_autre_super_admin_de_modifier_le_principal(
    creer_utilisateur,
):
    principal = _creer_super_admin(creer_utilisateur, est_principal=True)
    autre = _creer_super_admin(creer_utilisateur)

    with pytest.raises(PermissionDenied, match="protégé"):
        bloquer_utilisateur(acteur_id=autre.pk, cible_id=principal.pk)
    with pytest.raises(PermissionDenied, match="protégé"):
        debloquer_utilisateur(acteur_id=autre.pk, cible_id=principal.pk)

    principal.refresh_from_db()
    assert principal.is_blocked is False
    assert principal.role == Role.SUPER_ADMIN
    assert principal.est_principal is True

    with pytest.raises(PermissionDenied, match="propre statut"):
        bloquer_utilisateur(acteur_id=principal.pk, cible_id=principal.pk)


@pytest.mark.django_db
def test_reserve_la_suspension_dun_super_admin_au_principal(creer_utilisateur):
    principal = _creer_super_admin(creer_utilisateur, est_principal=True)
    autre = _creer_super_admin(creer_utilisateur)

    with pytest.raises(PermissionDenied, match="propre statut"):
        bloquer_utilisateur(acteur_id=autre.pk, cible_id=autre.pk)

    cible = bloquer_utilisateur(acteur_id=principal.pk, cible_id=autre.pk)
    assert cible.is_blocked is True

    audit = AuditLog.objects.get(action="USER_BLOCKED", cible=str(autre.pk))
    assert audit.acteur_id == str(principal.pk)
    assert json.loads(audit.details)["type"] == "SUPER_ADMIN_SUSPENDU"

    membre = creer_utilisateur()
    resultat = bloquer_utilisateur(acteur_id=autre.pk, cible_id=membre.pk)
    assert resultat.is_blocked is True

    debloque = debloquer_utilisateur(acteur_id=principal.pk, cible_id=autre.pk)
    assert debloque.is_blocked is False
    audit_deblocage = AuditLog.objects.get(
        action="USER_UNBLOCKED", cible=str(autre.pk)
    )
    assert json.loads(audit_deblocage.details)["type"] == "SUPER_ADMIN_REACTIVE"


@pytest.mark.django_db
def test_principal_non_retrogradable_et_statut_immuable(creer_utilisateur):
    principal = _creer_super_admin(creer_utilisateur, est_principal=True)
    _creer_super_admin(creer_utilisateur)

    with pytest.raises(Conflit, match="ne peut pas être rétrogradé"):
        creer_super_admin_depuis_seed_ou_cli(
            principal.pk, est_principal=False, origine="CLI"
        )

    principal.refresh_from_db()
    assert principal.role == Role.SUPER_ADMIN
    assert principal.est_principal is True
    assert not AuditLog.objects.filter(action="SUPER_ADMIN_PROMU").exists()


@pytest.mark.django_db
def test_bloquer_un_super_admin_non_principal_par_un_pair_est_refuse(
    creer_utilisateur,
):
    principal = _creer_super_admin(creer_utilisateur, est_principal=True)
    premier = _creer_super_admin(creer_utilisateur)
    second = _creer_super_admin(creer_utilisateur)

    with pytest.raises(PermissionDenied, match="Seul le SUPER_ADMIN principal"):
        bloquer_utilisateur(acteur_id=premier.pk, cible_id=second.pk)

    # Le principal reste le seul à pouvoir agir.
    bloquer_utilisateur(acteur_id=principal.pk, cible_id=second.pk)


@pytest.mark.django_db
def test_verifier_gestion_super_admin_messages(creer_utilisateur):
    _creer_super_admin(creer_utilisateur, est_principal=True)
    premier = _creer_super_admin(creer_utilisateur)
    second = _creer_super_admin(creer_utilisateur)

    with pytest.raises(PermissionDenied, match="propre statut"):
        verifier_gestion_super_admin(premier, premier, "SUSPENSION")
    with pytest.raises(PermissionDenied, match="Seul le SUPER_ADMIN principal"):
        verifier_gestion_super_admin(second, premier, "SUSPENSION")
    with pytest.raises(PermissionDenied, match="réactiver"):
        verifier_gestion_super_admin(second, premier, "REACTIVATION")
