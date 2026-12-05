"""Sérialiseurs transverses."""

from rest_framework import serializers


class SerializerStrict(serializers.Serializer):
    """Refuse tout champ non déclaré (400), comme le ValidationPipe NestJS.

    DRF ignore silencieusement les champs inconnus par défaut : ce mixin
    rétablit le comportement attendu par le contrat pour `role`,
    `estPrincipal`, `isBlocked`, etc.
    """

    def to_internal_value(self, data):
        if hasattr(data, "keys"):
            inconnus = sorted(set(data.keys()) - set(self.fields.keys()))
            if inconnus:
                raise serializers.ValidationError(
                    {
                        champ: "Champ non autorisé."
                        for champ in inconnus
                    }
                )
        return super().to_internal_value(data)
