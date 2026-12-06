"""Sérialiseurs des routes de paiement (formes camelCase du contrat)."""

from rest_framework import serializers

from apps.core.serializers import SerializerStrict
from apps.payments.models import PaymentProvider
from apps.tontines.serializers import en_iso

PROVIDERS_PAYANTS = [
    PaymentProvider.WAVE,
    PaymentProvider.ORANGE_MONEY,
    PaymentProvider.PAYTECH,
    PaymentProvider.PAYDUNYA,
]


class PayerCotisationSerializer(SerializerStrict):
    provider = serializers.ChoiceField(choices=PROVIDERS_PAYANTS)
    cycleConcerne = serializers.IntegerField(min_value=1, required=False)


class InitierPassageAdminSerializer(SerializerStrict):
    provider = serializers.ChoiceField(choices=PROVIDERS_PAYANTS)
    telephone = serializers.RegexField(r"^\+?\d{9,15}$", required=False)


class ConfirmerPassageAdminSerializer(SerializerStrict):
    referenceInterne = serializers.CharField(max_length=200)


class TransactionSerializer(serializers.Serializer):
    id = serializers.CharField()
    type = serializers.CharField()
    statut = serializers.CharField()
    provider = serializers.CharField(allow_null=True)
    referenceExterne = serializers.CharField(allow_null=True)
    montantBrut = serializers.IntegerField()
    montantCommission = serializers.IntegerField()
    montantNet = serializers.IntegerField()
    userId = serializers.CharField()
    beneficiaireUserId = serializers.CharField(allow_null=True)
    tontineId = serializers.CharField(allow_null=True)
    tontineMemberId = serializers.CharField(allow_null=True)
    cycleConcerne = serializers.IntegerField(allow_null=True)
    createdAt = serializers.CharField()
    updatedAt = serializers.CharField()
    tontineNom = serializers.CharField(allow_null=True)


class ReponsePaiementEnAttenteSerializer(serializers.Serializer):
    statut = serializers.CharField()
    referenceInterne = serializers.CharField()
    referenceExterne = serializers.CharField()
    montant = serializers.IntegerField()
    cycle = serializers.IntegerField(required=False)
    message = serializers.CharField()


class TarifPassageAdminSerializer(serializers.Serializer):
    fraisPassageAdminFcfa = serializers.IntegerField()


class ReponsePassageAdminSerializer(serializers.Serializer):
    message = serializers.CharField()
    statut = serializers.CharField(required=False)
    referenceInterne = serializers.CharField(required=False)
    referenceExterne = serializers.CharField(required=False)
    montant = serializers.IntegerField()
    provider = serializers.CharField(required=False)
    role = serializers.CharField(required=False)


class ReponseWebhookSerializer(serializers.Serializer):
    received = serializers.BooleanField()
    statut = serializers.CharField(required=False)
    type = serializers.CharField(required=False)
    message = serializers.CharField(required=False)


def serialiser_transaction(transaction) -> dict:
    """Construit la forme § 2.9, avec `tontineNom` non null si tontine présente."""
    return {
        "id": str(transaction.pk),
        "type": transaction.type,
        "statut": transaction.statut,
        "provider": transaction.provider,
        "referenceExterne": transaction.reference_externe,
        "montantBrut": transaction.montant_brut,
        "montantCommission": transaction.montant_commission,
        "montantNet": transaction.montant_net,
        "userId": str(transaction.user_id),
        "beneficiaireUserId": (
            str(transaction.beneficiaire_id)
            if transaction.beneficiaire_id
            else None
        ),
        "tontineId": str(transaction.tontine_id) if transaction.tontine_id else None,
        "tontineMemberId": (
            str(transaction.tontine_member_id)
            if transaction.tontine_member_id
            else None
        ),
        "cycleConcerne": transaction.cycle_concerne,
        "createdAt": en_iso(transaction.created_at),
        "updatedAt": en_iso(transaction.updated_at),
        "tontineNom": transaction.tontine.nom if transaction.tontine_id else None,
    }
