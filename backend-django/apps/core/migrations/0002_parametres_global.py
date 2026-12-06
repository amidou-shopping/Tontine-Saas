"""Crée le singleton des paramètres de la plateforme.

Les valeurs par défaut du modèle portent la grille cible ; la ligne existe
donc dès l'installation, ce qui évite tout accès à un objet absent dans les
services financiers.
"""

from django.db import migrations


def creer_parametres(apps, schema_editor):
    ParametresPlateforme = apps.get_model("core", "ParametresPlateforme")
    ParametresPlateforme.objects.get_or_create(cle="global")


def supprimer_parametres(apps, schema_editor):
    ParametresPlateforme = apps.get_model("core", "ParametresPlateforme")
    ParametresPlateforme.objects.filter(cle="global").delete()


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(creer_parametres, supprimer_parametres),
    ]
