"""Sérialiseurs des tontines, membres et demandes d'adhésion.

Les fonctions `serialiser_*` produisent exactement les formes camelCase du
contrat NestJS (montants FCFA entiers, UUID en chaîne, dates ISO 8601 UTC).
Les classes DRF servent à la validation des corps de requête et à la
documentation OpenAPI.
"""

from datetime import timezone

from rest_framework import serializers

from apps.accounts.models import User
from apps.core.serializers import SerializerStrict
from apps.tontines.models import JourSemaine, TontineType


def en_iso(valeur) -> str | None:
    """Date ISO 8601 UTC avec suffixe `Z` (forme renvoyée par NestJS)."""
    if valeur is None:
        return None
    if valeur.tzinfo is None:
        valeur = valeur.replace(tzinfo=timezone.utc)
    return valeur.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def serialiser_utilisateur_reduit(utilisateur: User) -> dict:
    return {
        "id": str(utilisateur.pk),
        "nom": utilisateur.nom,
        "prenom": utilisateur.prenom,
        "email": utilisateur.email,
    }


def serialiser_tontine_base(tontine) -> dict:
    """`TontineBase` (§ 2.4 du contrat)."""
    return {
        "id": str(tontine.pk),
        "nom": tontine.nom,
        "description": tontine.description,
        "type": tontine.type,
        "montantCotisation": tontine.montant_cotisation,
        "frequence": tontine.frequence,
        "jourCotisation": tontine.jour_cotisation,
        "tauxCommission": tontine.taux_commission_points_base / 10000,
        "nombreMaxMembres": tontine.nombre_max_membres,
        "statut": tontine.statut,
        "dateDebut": en_iso(tontine.date_debut),
        "cycleActuel": tontine.cycle_actuel,
        "codeInvitation": tontine.code_invitation,
        "suppressionDemandeeAt": en_iso(tontine.suppression_demandee_at),
        "createurId": str(tontine.createur_id),
        "createdAt": en_iso(tontine.created_at),
        "updatedAt": en_iso(tontine.updated_at),
    }


def serialiser_tontine_avec_createur(tontine) -> dict:
    """`TontineAvecCreateur` (§ 2.5)."""
    donnees = serialiser_tontine_base(tontine)
    donnees["createur"] = {
        "nom": tontine.createur.nom,
        "prenom": tontine.createur.prenom,
    }
    donnees["_count"] = {
        "membres": getattr(
            tontine, "nombre_membres", tontine.membres.count()
        )
    }
    return donnees


def serialiser_membre(membre) -> dict:
    """`TontineMember` (§ 2.7)."""
    return {
        "id": str(membre.pk),
        "tontineId": str(membre.tontine_id),
        "userId": str(membre.user_id),
        "ordrePassage": membre.ordre_passage,
        "statut": membre.statut,
        "aDejaRecu": membre.a_deja_recu,
        "dateReception": en_iso(membre.date_reception),
        "joinedAt": en_iso(membre.joined_at),
        "user": serialiser_utilisateur_reduit(membre.user),
    }


def serialiser_demande(demande, avec_tontine: bool = False) -> dict:
    """`DemandeAdhesion` (§ 2.8)."""
    donnees = {
        "id": str(demande.pk),
        "tontineId": str(demande.tontine_id),
        "userId": str(demande.user_id),
        "statut": demande.statut,
        "motifRefus": demande.motif_refus,
        "traiteeParId": (
            str(demande.traitee_par_id)
            if demande.traitee_par_id is not None
            else None
        ),
        "createdAt": en_iso(demande.created_at),
        "traiteeAt": en_iso(demande.traitee_at),
        "user": serialiser_utilisateur_reduit(demande.user),
    }
    if avec_tontine:
        donnees["tontine"] = {
            "id": str(demande.tontine.pk),
            "nom": demande.tontine.nom,
            "codeInvitation": demande.tontine.code_invitation,
            "statut": demande.tontine.statut,
        }
    return donnees


def serialiser_tontine_admin(tontine) -> dict:
    """`TontineAdmin` (§ 2.6) : demandes en attente et membres inclus."""
    donnees = serialiser_tontine_base(tontine)
    donnees["createur"] = {
        "id": str(tontine.createur.pk),
        "nom": tontine.createur.nom,
        "prenom": tontine.createur.prenom,
        "email": tontine.createur.email,
    }
    membres = list(tontine.membres.all())
    demandes = list(tontine.demandes_adhesion.all())
    donnees["_count"] = {
        "membres": getattr(tontine, "nombre_membres", len(membres)),
        "demandesAdhesion": getattr(
            tontine, "nombre_demandes", len(demandes)
        ),
    }
    donnees["demandesAdhesion"] = [
        serialiser_demande(demande) for demande in demandes
    ]
    donnees["membres"] = [serialiser_membre(membre) for membre in membres]
    return donnees


# --- Validation des corps de requête ----------------------------------------


class CreateTontineSerializer(SerializerStrict):
    nom = serializers.CharField(
        max_length=200,
        error_messages={
            "blank": "Le nom de la tontine est obligatoire.",
            "max_length": "Le nom ne doit pas dépasser 200 caractères.",
        },
    )
    description = serializers.CharField(
        required=False,
        allow_blank=True,
        allow_null=True,
    )
    type = serializers.ChoiceField(
        choices=TontineType.choices,
        required=False,
        default=TontineType.CLASSIQUE,
        error_messages={"invalid_choice": "Type de tontine invalide."},
    )
    montantCotisation = serializers.IntegerField(
        min_value=1,
        error_messages={
            "min_value": "Le montant de cotisation doit être un entier positif.",
            "invalid": "Le montant de cotisation doit être un entier en FCFA.",
        },
    )
    jourCotisation = serializers.ChoiceField(
        choices=JourSemaine.choices,
        error_messages={
            "invalid_choice": (
                "Jour de cotisation invalide (LUNDI à DIMANCHE attendu)."
            ),
            "required": "Le jour de cotisation est obligatoire.",
        },
    )
    nombreMaxMembres = serializers.IntegerField(
        min_value=2,
        max_value=100,
        error_messages={
            "min_value": "Une tontine doit compter au moins 2 membres.",
            "max_value": "Une tontine ne peut pas compter plus de 100 membres.",
            "invalid": "Le nombre de membres doit être un entier.",
        },
    )


class RejoindreParCodeSerializer(SerializerStrict):
    codeInvitation = serializers.CharField(
        min_length=4,
        max_length=20,
        error_messages={
            "min_length": "Code d'invitation invalide.",
            "max_length": "Code d'invitation invalide.",
            "blank": "Code d'invitation invalide.",
        },
    )


class AjouterMembreSerializer(SerializerStrict):
    userId = serializers.CharField(
        error_messages={"blank": "L'identifiant du membre est obligatoire."}
    )


class RepondreDemandeSerializer(SerializerStrict):
    motifRefus = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=300,
        error_messages={
            "max_length": "Le motif ne doit pas dépasser 300 caractères."
        },
    )


# --- Schémas de réponse (documentation OpenAPI ; aucune logique) -------------


class UtilisateurReduitSerializer(serializers.Serializer):
    id = serializers.CharField()
    nom = serializers.CharField()
    prenom = serializers.CharField()
    email = serializers.EmailField()


class TontineResumeSerializer(serializers.Serializer):
    id = serializers.CharField()
    nom = serializers.CharField()
    codeInvitation = serializers.CharField()
    statut = serializers.CharField()


class TontineBaseSerializer(serializers.Serializer):
    id = serializers.CharField()
    nom = serializers.CharField()
    description = serializers.CharField(allow_null=True)
    type = serializers.CharField()
    montantCotisation = serializers.IntegerField()
    frequence = serializers.CharField()
    jourCotisation = serializers.CharField()
    tauxCommission = serializers.FloatField()
    nombreMaxMembres = serializers.IntegerField()
    statut = serializers.CharField()
    dateDebut = serializers.DateTimeField(allow_null=True)
    cycleActuel = serializers.IntegerField()
    codeInvitation = serializers.CharField()
    suppressionDemandeeAt = serializers.DateTimeField(allow_null=True)
    createurId = serializers.CharField()
    createdAt = serializers.DateTimeField()
    updatedAt = serializers.DateTimeField()


class CreateurTontineSerializer(serializers.Serializer):
    nom = serializers.CharField()
    prenom = serializers.CharField()


class CompteMembresSerializer(serializers.Serializer):
    membres = serializers.IntegerField()


class CompteAdminSerializer(serializers.Serializer):
    membres = serializers.IntegerField()
    demandesAdhesion = serializers.IntegerField()


class TontineAvecCreateurSerializer(TontineBaseSerializer):
    createur = CreateurTontineSerializer()
    _count = CompteMembresSerializer()


class TontineMemberSerializer(serializers.Serializer):
    id = serializers.CharField()
    tontineId = serializers.CharField()
    userId = serializers.CharField()
    ordrePassage = serializers.IntegerField()
    statut = serializers.CharField()
    aDejaRecu = serializers.BooleanField()
    dateReception = serializers.DateTimeField(allow_null=True)
    joinedAt = serializers.DateTimeField()
    user = UtilisateurReduitSerializer()


class DemandeAdhesionSerializer(serializers.Serializer):
    id = serializers.CharField()
    tontineId = serializers.CharField()
    userId = serializers.CharField()
    statut = serializers.CharField()
    motifRefus = serializers.CharField(allow_null=True)
    traiteeParId = serializers.CharField(allow_null=True)
    createdAt = serializers.DateTimeField()
    traiteeAt = serializers.DateTimeField(allow_null=True)
    tontine = TontineResumeSerializer()
    user = UtilisateurReduitSerializer()


class DemandeAdhesionSansTontineSerializer(serializers.Serializer):
    id = serializers.CharField()
    tontineId = serializers.CharField()
    userId = serializers.CharField()
    statut = serializers.CharField()
    motifRefus = serializers.CharField(allow_null=True)
    traiteeParId = serializers.CharField(allow_null=True)
    createdAt = serializers.DateTimeField()
    traiteeAt = serializers.DateTimeField(allow_null=True)
    user = UtilisateurReduitSerializer()


class DemandeAdhesionDetailSerializer(DemandeAdhesionSerializer):
    dejaTraitee = serializers.BooleanField()
    message = serializers.CharField()


class TontineAdminSerializer(TontineBaseSerializer):
    createur = UtilisateurReduitSerializer()
    _count = CompteAdminSerializer()
    demandesAdhesion = DemandeAdhesionSansTontineSerializer(many=True)
    membres = TontineMemberSerializer(many=True)


class ReponseDemandeCreeeSerializer(serializers.Serializer):
    message = serializers.CharField()
    demandeId = serializers.CharField()
    statut = serializers.CharField()
    tontineId = serializers.CharField()


class ReponseDemandeTraiteeSerializer(serializers.Serializer):
    message = serializers.CharField()
    accepte = serializers.BooleanField()
    userId = serializers.CharField()
    nomTontine = serializers.CharField()
    motif = serializers.CharField(required=False)


class ReponseMessageTontineSerializer(serializers.Serializer):
    message = serializers.CharField()


class ReponseMembreRechercheSerializer(serializers.Serializer):
    id = serializers.CharField()
    nom = serializers.CharField()
    prenom = serializers.CharField()
    email = serializers.EmailField()
    telephone = serializers.CharField()


__all__ = [
    "AjouterMembreSerializer",
    "CreateTontineSerializer",
    "DemandeAdhesionDetailSerializer",
    "DemandeAdhesionSerializer",
    "RepondreDemandeSerializer",
    "RejoindreParCodeSerializer",
    "ReponseDemandeCreeeSerializer",
    "ReponseDemandeTraiteeSerializer",
    "ReponseMembreRechercheSerializer",
    "ReponseMessageTontineSerializer",
    "TontineAdminSerializer",
    "TontineAvecCreateurSerializer",
    "TontineBaseSerializer",
    "TontineMemberSerializer",
    "serialiser_demande",
    "serialiser_membre",
    "serialiser_tontine_admin",
    "serialiser_tontine_avec_createur",
    "serialiser_tontine_base",
]
