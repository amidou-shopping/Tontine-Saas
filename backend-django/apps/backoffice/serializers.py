"""Sérialiseurs du back-office (`/api/admin`)."""

from rest_framework import serializers

from apps.tontines.serializers import TontineBaseSerializer


class PeriodeSerializer(serializers.Serializer):
    dateDebut = serializers.CharField(allow_null=True)
    dateFin = serializers.CharField(allow_null=True)


class ChiffreAffairesSerializer(serializers.Serializer):
    total = serializers.IntegerField()
    commissions = serializers.IntegerField()
    abonnements = serializers.IntegerField()


class GmvSerializer(serializers.Serializer):
    montantTotal = serializers.IntegerField()
    nombreTransactions = serializers.IntegerField()


class UtilisateursStatsSerializer(serializers.Serializer):
    total = serializers.IntegerField()
    bloques = serializers.IntegerField()


class DashboardSerializer(serializers.Serializer):
    periode = PeriodeSerializer()
    chiffreAffaires = ChiffreAffairesSerializer()
    gmv = GmvSerializer()
    utilisateurs = UtilisateursStatsSerializer()
    tontinesActives = serializers.IntegerField()


class RevenuePointSerializer(serializers.Serializer):
    date = serializers.CharField()
    commissions = serializers.IntegerField()
    abonnements = serializers.IntegerField()


class RevenueTimeseriesSerializer(serializers.Serializer):
    data = RevenuePointSerializer(many=True)


class UserAdminSerializer(serializers.Serializer):
    id = serializers.CharField()
    nom = serializers.CharField()
    prenom = serializers.CharField()
    email = serializers.EmailField()
    telephone = serializers.CharField()
    role = serializers.CharField()
    estPrincipal = serializers.BooleanField()
    isBlocked = serializers.BooleanField()
    isVerified = serializers.BooleanField()
    createdAt = serializers.CharField()


class UserAdminListSerializer(serializers.Serializer):
    data = UserAdminSerializer(many=True)
    total = serializers.IntegerField()
    page = serializers.IntegerField()
    limit = serializers.IntegerField()


class UserAdminBrefSerializer(serializers.Serializer):
    id = serializers.CharField()
    email = serializers.EmailField()
    role = serializers.CharField()
    estPrincipal = serializers.BooleanField()
    isBlocked = serializers.BooleanField()


class ReponseBlocageSerializer(serializers.Serializer):
    message = serializers.CharField()
    user = UserAdminBrefSerializer()


class CreateurBackofficeSerializer(serializers.Serializer):
    id = serializers.CharField()
    nom = serializers.CharField()
    prenom = serializers.CharField()
    email = serializers.EmailField()


class CompteBackofficeSerializer(serializers.Serializer):
    membres = serializers.IntegerField()
    transactions = serializers.IntegerField()


class TontineBackofficeSerializer(TontineBaseSerializer):
    createur = CreateurBackofficeSerializer()
    _count = CompteBackofficeSerializer()


class ReponseAvertissementSerializer(serializers.Serializer):
    suppressionDemandeeAt = serializers.CharField()
    delaiJours = serializers.IntegerField()
    supprimableLe = serializers.CharField()


class ReponseMessageBackofficeSerializer(serializers.Serializer):
    message = serializers.CharField()


class AuditLogSerializer(serializers.Serializer):
    id = serializers.CharField()
    action = serializers.CharField()
    cible = serializers.CharField()
    details = serializers.CharField(allow_null=True)
    acteurId = serializers.CharField()
    createdAt = serializers.CharField()


class AuditLogListSerializer(serializers.Serializer):
    data = AuditLogSerializer(many=True)
    total = serializers.IntegerField()
    page = serializers.IntegerField()
    limit = serializers.IntegerField()


def serialiser_utilisateur_bref(utilisateur) -> dict:
    return {
        "id": str(utilisateur.pk),
        "email": utilisateur.email,
        "role": utilisateur.role,
        "estPrincipal": utilisateur.est_principal,
        "isBlocked": utilisateur.is_blocked,
    }
