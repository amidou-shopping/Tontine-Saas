"""Paramètres globaux de la plateforme (singleton `cle = "global"`).

Taux en points de base entiers (300 = 3 %), montants FCFA entiers. Aucun
float n'est stocké pour de l'argent. Les surcharges d'environnement sont
appliquées par les services qui lisent ces paramètres, jamais ici.
"""

import uuid

from django.db import models


class ParametresPlateforme(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    cle = models.CharField(max_length=32, unique=True, default="global")

    # Règles financières.
    taux_commission_points_base = models.PositiveIntegerField(default=300)
    taux_amende_points_base = models.PositiveIntegerField(default=1000)
    delai_grace_heures = models.PositiveIntegerField(default=24)
    delai_avertissement_suppression_jours = models.PositiveIntegerField(default=7)
    nombre_max_super_admins = models.PositiveIntegerField(default=3)
    frais_passage_admin_fcfa = models.PositiveBigIntegerField(default=1000)

    # Grille d'abonnement cible (§ 9.2 du contrat).
    prix_member_mensuel_fcfa = models.PositiveBigIntegerField(default=500)
    prix_member_annuel_fcfa = models.PositiveBigIntegerField(default=5000)
    prix_admin_mensuel_fcfa = models.PositiveBigIntegerField(default=1500)
    prix_admin_annuel_fcfa = models.PositiveBigIntegerField(default=10000)
    limite_tontines_member = models.PositiveIntegerField(default=2)
    limite_tontines_admin = models.PositiveIntegerField(default=3)
    duree_essai_jours = models.PositiveIntegerField(default=180)
    duree_abonnement_jours = models.PositiveIntegerField(default=30)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "parametres_plateforme"
        verbose_name = "paramètres de la plateforme"
        verbose_name_plural = "paramètres de la plateforme"

    def __str__(self) -> str:
        return f"Paramètres {self.cle}"

    @classmethod
    def charger(cls) -> "ParametresPlateforme":
        """Retourne le singleton, en le créant si la migration n'a pas pu."""
        parametres = cls.objects.filter(cle="global").first()
        if parametres is None:
            parametres = cls.objects.create(cle="global")
        return parametres

    @property
    def taux_commission(self) -> float:
        """Valeur lisible (0.03) pour la sérialisation ; calcul en points."""
        return self.taux_commission_points_base / 10000

    @property
    def taux_amende(self) -> float:
        return self.taux_amende_points_base / 10000
