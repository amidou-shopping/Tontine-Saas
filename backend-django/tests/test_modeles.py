"""Modèles, contraintes et stockage entier des montants."""

import uuid

import pytest
from django.apps import apps
from django.db import IntegrityError, transaction
from django.db.models import DecimalField, FloatField, PositiveBigIntegerField

from apps.accounts.models import Role, User
from apps.core.models import ParametresPlateforme
from apps.subscriptions.models import Subscription
from apps.tontines.models import MemberStatus, Tontine, TontineMember, TontineStatus


@pytest.mark.django_db
def test_utilisateur_uuid_role_et_mot_de_passe(creer_utilisateur):
    utilisateur = creer_utilisateur(password="Secret-123!")

    assert isinstance(utilisateur.pk, uuid.UUID)
    assert utilisateur.role == Role.MEMBER
    assert utilisateur.est_principal is False
    assert utilisateur.is_blocked is False
    assert utilisateur.check_password("Secret-123!") is True
    assert utilisateur.nom_complet == "Prenom Nom"


@pytest.mark.django_db
def test_email_et_telephone_uniques(creer_utilisateur):
    existant = creer_utilisateur()

    with pytest.raises(IntegrityError):
        with transaction.atomic():
            creer_utilisateur(email=existant.email)

    with pytest.raises(IntegrityError):
        with transaction.atomic():
            creer_utilisateur(telephone=existant.telephone)


@pytest.mark.django_db
def test_un_seul_super_admin_principal(creer_utilisateur):
    creer_utilisateur(role=Role.SUPER_ADMIN, est_principal=True)

    with pytest.raises(IntegrityError):
        with transaction.atomic():
            creer_utilisateur(role=Role.SUPER_ADMIN, est_principal=True)

    # Les autres SUPER_ADMIN restent autorisés.
    autre = creer_utilisateur(role=Role.SUPER_ADMIN, est_principal=False)
    assert autre.est_principal is False


@pytest.mark.django_db
def test_parametres_plateforme_singleton(creer_utilisateur):
    parametres = ParametresPlateforme.charger()

    assert parametres.cle == "global"
    assert parametres.taux_commission_points_base == 300
    assert parametres.taux_amende_points_base == 1000
    assert parametres.delai_grace_heures == 24
    assert parametres.nombre_max_super_admins == 3
    assert parametres.frais_passage_admin_fcfa == 1000
    assert parametres.prix_member_mensuel_fcfa == 500
    assert parametres.prix_member_annuel_fcfa == 5000
    assert parametres.prix_admin_mensuel_fcfa == 1500
    assert parametres.prix_admin_annuel_fcfa == 10000
    assert parametres.limite_tontines_member == 2
    assert parametres.limite_tontines_admin == 3
    assert parametres.duree_essai_jours == 180
    assert parametres.duree_abonnement_jours == 30


def test_aucun_champ_monetaire_en_flottant_ou_decimal():
    modeles = apps.get_models()
    for modele in modeles:
        for champ in modele._meta.concrete_fields:
            assert not isinstance(champ, (FloatField, DecimalField)), (
                f"{modele._meta.label}.{champ.name} ne doit pas être un flottant "
                "ni un Decimal."
            )


def test_montants_en_entiers_positifs():
    champs = {
        "tontines.Tontine": ["montant_cotisation"],
        "payments.Transaction": [
            "montant_brut",
            "montant_commission",
            "montant_net",
        ],
        "payments.AmendeRetard": ["montant"],
        "payments.PendingPayment": ["montant_brut"],
        "subscriptions.Subscription": ["prix_mensuel"],
        "core.ParametresPlateforme": [
            "frais_passage_admin_fcfa",
            "prix_member_mensuel_fcfa",
            "prix_member_annuel_fcfa",
            "prix_admin_mensuel_fcfa",
            "prix_admin_annuel_fcfa",
        ],
    }
    for label, noms in champs.items():
        modele = apps.get_model(label)
        for nom in noms:
            champ = modele._meta.get_field(nom)
            assert isinstance(champ, PositiveBigIntegerField), (
                f"{label}.{nom} doit être un PositiveBigIntegerField."
            )


@pytest.mark.django_db
def test_tontine_et_participations(creer_utilisateur):
    createur = creer_utilisateur(role=Role.ADMIN_TONTINE)
    membre = creer_utilisateur()

    tontine = Tontine.objects.create(
        nom="Tontine de test",
        montant_cotisation=10000,
        nombre_max_membres=4,
        code_invitation="TEST1234",
        createur=createur,
        statut=TontineStatus.ACTIVE,
    )
    participation = TontineMember.objects.create(
        tontine=tontine,
        user=membre,
        ordre_passage=1,
    )

    assert participation.statut == MemberStatus.ACTIF
    assert participation.a_deja_recu is False

    with pytest.raises(IntegrityError):
        with transaction.atomic():
            TontineMember.objects.create(
                tontine=tontine,
                user=membre,
                ordre_passage=2,
            )

    autre = creer_utilisateur()
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            TontineMember.objects.create(
                tontine=tontine,
                user=autre,
                ordre_passage=1,
            )


@pytest.mark.django_db
def test_abonnement_unique_par_utilisateur(creer_utilisateur):
    utilisateur = creer_utilisateur()
    Subscription.objects.create(user=utilisateur, plan="GRATUIT")

    with pytest.raises(IntegrityError):
        with transaction.atomic():
            Subscription.objects.create(user=utilisateur, plan="STANDARD")


@pytest.mark.django_db
def test_utilisateur_bloque_refuse_par_le_backend():
    from apps.core.backends import TontineModelBackend

    utilisateur = User(
        email="bloque@example.com",
        telephone="+221770009999",
        nom="Nom",
        prenom="Prenom",
        is_blocked=True,
    )
    assert TontineModelBackend().user_can_authenticate(utilisateur) is False
