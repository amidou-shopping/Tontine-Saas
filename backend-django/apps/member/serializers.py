"""Sérialiseurs de l'espace membre (`/api/member`)."""

from rest_framework import serializers

from apps.accounts.models import User
from apps.core.serializers import SerializerStrict
from apps.subscriptions.services import serialiser_abonnement
from apps.tontines.serializers import (
    TontineBaseSerializer,
    TontineMemberSerializer,
    en_iso,
    serialiser_tontine_base,
)

MOTIF_TELEPHONE = r"^\+221[0-9]{9}$"
MESSAGE_TELEPHONE = "Numéro sénégalais requis, format +221XXXXXXXXX."


def serialiser_profil(utilisateur: User) -> dict:
    """Forme `UserProfil` (§ 2.2 du contrat)."""
    abonnement = getattr(utilisateur, "abonnement", None)
    return {
        "id": str(utilisateur.pk),
        "email": utilisateur.email,
        "telephone": utilisateur.telephone,
        "nom": utilisateur.nom,
        "prenom": utilisateur.prenom,
        "role": utilisateur.role,
        "isVerified": utilisateur.is_verified,
        "avatarUrl": utilisateur.avatar_url,
        "createdAt": en_iso(utilisateur.created_at),
        "abonnement": (
            serialiser_abonnement(abonnement) if abonnement is not None else None
        ),
    }


def serialiser_utilisateur_profil(utilisateur: User) -> dict:
    """Bloc `user` renvoyé après `PATCH /member/profil`."""
    return {
        "id": str(utilisateur.pk),
        "email": utilisateur.email,
        "telephone": utilisateur.telephone,
        "nom": utilisateur.nom,
        "prenom": utilisateur.prenom,
        "role": utilisateur.role,
        "isVerified": utilisateur.is_verified,
        "avatarUrl": utilisateur.avatar_url,
    }


def serialiser_notification(notification) -> dict:
    """Forme `Notification` (§ 2.10)."""
    return {
        "id": str(notification.pk),
        "userId": str(notification.user_id),
        "titre": notification.titre,
        "message": notification.message,
        "type": notification.type,
        "lien": notification.lien,
        "lue": notification.lue,
        "createdAt": en_iso(notification.created_at),
    }


def serialiser_transaction_membre(transaction) -> dict:
    """Forme allégée de `Transaction` attendue par l'historique membre."""
    return {
        "id": str(transaction.pk),
        "type": transaction.type,
        "statut": transaction.statut,
        "montantBrut": transaction.montant_brut,
        "montantCommission": transaction.montant_commission,
        "montantNet": transaction.montant_net,
        "provider": transaction.provider,
        "referenceExterne": transaction.reference_externe,
        "cycleConcerne": transaction.cycle_concerne,
        "tontineId": (
            str(transaction.tontine_id) if transaction.tontine_id else None
        ),
        "tontineNom": (
            transaction.tontine.nom if transaction.tontine_id else None
        ),
        "createdAt": en_iso(transaction.created_at),
    }


class UpdateProfilSerializer(SerializerStrict):
    nom = serializers.CharField(
        required=False,
        min_length=1,
        max_length=80,
        allow_blank=False,
        error_messages={
            "blank": "Le nom est obligatoire.",
            "min_length": "Le nom doit contenir au moins 1 caractère.",
            "max_length": "Le nom ne doit pas dépasser 80 caractères.",
        },
    )
    prenom = serializers.CharField(
        required=False,
        min_length=1,
        max_length=80,
        allow_blank=False,
        error_messages={
            "blank": "Le prénom est obligatoire.",
            "min_length": "Le prénom doit contenir au moins 1 caractère.",
            "max_length": "Le prénom ne doit pas dépasser 80 caractères.",
        },
    )
    telephone = serializers.RegexField(
        MOTIF_TELEPHONE,
        required=False,
        error_messages={"invalid": MESSAGE_TELEPHONE},
    )


class AbonnementProfilSerializer(serializers.Serializer):
    id = serializers.CharField()
    userId = serializers.CharField(allow_null=True)
    plan = serializers.CharField()
    prixMensuel = serializers.IntegerField()
    dateDebut = serializers.DateTimeField()
    dateFin = serializers.DateTimeField(allow_null=True)
    actif = serializers.BooleanField()
    enEssai = serializers.BooleanField()


class ProfilSerializer(serializers.Serializer):
    id = serializers.CharField()
    email = serializers.EmailField()
    telephone = serializers.CharField()
    nom = serializers.CharField()
    prenom = serializers.CharField()
    role = serializers.CharField()
    isVerified = serializers.BooleanField()
    avatarUrl = serializers.CharField(allow_null=True)
    createdAt = serializers.CharField()
    abonnement = AbonnementProfilSerializer(allow_null=True)


class UtilisateurProfilSerializer(serializers.Serializer):
    id = serializers.CharField()
    email = serializers.EmailField()
    telephone = serializers.CharField()
    nom = serializers.CharField()
    prenom = serializers.CharField()
    role = serializers.CharField()
    isVerified = serializers.BooleanField()
    avatarUrl = serializers.CharField(allow_null=True)


class ReponseProfilMajSerializer(serializers.Serializer):
    message = serializers.CharField()
    user = UtilisateurProfilSerializer()


class ArriereSerializer(serializers.Serializer):
    cycle = serializers.IntegerField()
    cotisationDue = serializers.IntegerField()
    amende = serializers.IntegerField()
    montantTotal = serializers.IntegerField()
    dateEcheance = serializers.CharField()


class TontineDashboardSerializer(serializers.Serializer):
    id = serializers.CharField()
    nom = serializers.CharField()
    description = serializers.CharField(allow_null=True)
    montantCotisation = serializers.IntegerField()
    frequence = serializers.CharField()
    prochainEcheance = serializers.CharField()
    monTour = serializers.IntegerField()
    cycleActuel = serializers.IntegerField()
    statutCotisation = serializers.CharField()
    arriere = ArriereSerializer(allow_null=True)
    codeInvitation = serializers.CharField()
    cycleCourantPaye = serializers.BooleanField()
    nombreTours = serializers.IntegerField()


class TransactionMembreSerializer(serializers.Serializer):
    id = serializers.CharField()
    type = serializers.CharField()
    statut = serializers.CharField()
    montantBrut = serializers.IntegerField()
    montantCommission = serializers.IntegerField()
    montantNet = serializers.IntegerField()
    provider = serializers.CharField(allow_null=True)
    referenceExterne = serializers.CharField(allow_null=True)
    cycleConcerne = serializers.IntegerField(allow_null=True)
    tontineId = serializers.CharField(allow_null=True)
    tontineNom = serializers.CharField(allow_null=True)
    createdAt = serializers.CharField()


class NotificationSerializer(serializers.Serializer):
    id = serializers.CharField()
    userId = serializers.CharField()
    titre = serializers.CharField()
    message = serializers.CharField()
    type = serializers.CharField()
    lien = serializers.CharField(allow_null=True)
    lue = serializers.BooleanField()
    createdAt = serializers.CharField()


class ReponseNotificationLueSerializer(serializers.Serializer):
    message = serializers.CharField()
    count = serializers.IntegerField()


class ContactSupportSerializer(serializers.Serializer):
    nom = serializers.CharField()
    telephone = serializers.CharField()
    lienWhatsApp = serializers.CharField()


class ReponseContactsSupportSerializer(serializers.Serializer):
    contacts = ContactSupportSerializer(many=True)


class CotisationDueSerializer(serializers.Serializer):
    tontine = serializers.CharField()
    tontineNom = serializers.CharField()
    tour = serializers.IntegerField()
    nombreTours = serializers.IntegerField()
    dateEcheance = serializers.CharField()
    montant = serializers.IntegerField()
    amende = serializers.IntegerField()
    montantTotal = serializers.IntegerField()
    statut = serializers.CharField()
    peutPayer = serializers.BooleanField()


class CreateurDetailSerializer(serializers.Serializer):
    id = serializers.CharField()
    nom = serializers.CharField()
    prenom = serializers.CharField()
    email = serializers.EmailField()
    telephone = serializers.CharField()


class TontineDetailSerializer(TontineBaseSerializer):
    createur = CreateurDetailSerializer()
    membres = TontineMemberSerializer(many=True)
    transactions = TransactionMembreSerializer(many=True)


def serialiser_detail_tontine(tontine, membres, transactions) -> dict:
    """Détail membre d'une tontine (§ 4.4)."""
    donnees = serialiser_tontine_base(tontine)
    donnees["createur"] = {
        "id": str(tontine.createur.pk),
        "nom": tontine.createur.nom,
        "prenom": tontine.createur.prenom,
        "email": tontine.createur.email,
        "telephone": tontine.createur.telephone,
    }
    donnees["membres"] = membres
    donnees["transactions"] = transactions
    return donnees
