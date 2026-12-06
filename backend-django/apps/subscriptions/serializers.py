"""Sérialiseurs des abonnements (`/api/subscriptions`)."""

from rest_framework import serializers

from apps.core.serializers import SerializerStrict
from apps.subscriptions.models import PlanAbonnement


class ChangerPlanSerializer(SerializerStrict):
    plan = serializers.ChoiceField(
        choices=PlanAbonnement.choices,
        error_messages={"invalid_choice": "Plan d'abonnement invalide."},
    )
    periodicite = serializers.ChoiceField(
        choices=[("MENSUEL", "Mensuel"), ("ANNUEL", "Annuel")],
        required=False,
        error_messages={"invalid_choice": "Périodicité invalide."},
    )


class SubscriptionSerializer(serializers.Serializer):
    id = serializers.CharField()
    userId = serializers.CharField(allow_null=True)
    plan = serializers.CharField()
    prixMensuel = serializers.IntegerField()
    dateDebut = serializers.DateTimeField()
    dateFin = serializers.DateTimeField(allow_null=True)
    actif = serializers.BooleanField()
    enEssai = serializers.BooleanField()


class PlanSerializer(serializers.Serializer):
    plan = serializers.CharField()
    libelle = serializers.CharField()
    prixMensuel = serializers.IntegerField()
    prixAnnuel = serializers.IntegerField()
    dureeEssaiJours = serializers.IntegerField()
    dureeJours = serializers.IntegerField()
    limiteTontines = serializers.IntegerField(allow_null=True)


class LimitesRoleSerializer(serializers.Serializer):
    essaiJours = serializers.IntegerField()
    limiteTontines = serializers.IntegerField(allow_null=True)
    prixMensuel = serializers.IntegerField()
    prixAnnuel = serializers.IntegerField()


class GrilleSerializer(serializers.Serializer):
    prixStandardFcfa = serializers.IntegerField()
    prixPremiumFcfa = serializers.IntegerField()
    limiteTontinesGratuites = serializers.IntegerField()
    limiteTontinesStandard = serializers.IntegerField()
    dureeEssaiJours = serializers.IntegerField()
    dureeAbonnementJours = serializers.IntegerField()
    prixAnnuelStandardFcfa = serializers.IntegerField()
    prixAnnuelPremiumFcfa = serializers.IntegerField()
    plans = PlanSerializer(many=True)
    limitesParRole = serializers.DictField(child=LimitesRoleSerializer())
