"""Règles d'abonnement (grille cible du cahier des charges).

- `GRATUIT` : essai gratuit de 6 mois (2 tontines pour un MEMBER, 3 pour un
  ADMIN_TONTINE) ou formule gratuite après expiration ;
- `STANDARD` : formule mensuelle (500 F membre / 1 500 F admin) ;
- `PREMIUM` : formule annuelle (5 000 F membre / 10 000 F admin) ;
- `SUPER_ADMIN` : gratuit et illimité.

Le frontend ne connaît que `GRATUIT | STANDARD | PREMIUM` : `STANDARD` est la
formule mensuelle, `PREMIUM` l'annuelle. La `periodicite` optionnelle permet de
choisir explicitement `MENSUEL` ou `ANNUEL`. Tous les montants sont des entiers
FCFA : aucun float n'est stocké ni renvoyé.
"""

import os
from datetime import timedelta

from django.db import connection, transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.accounts.models import Role
from apps.audit.services import journaliser
from apps.core.api_errors import Conflit, RequeteInvalide
from apps.core.models import ParametresPlateforme
from apps.subscriptions.models import PlanAbonnement, Subscription
from apps.tontines.models import Tontine

PERIODICITES = ("MENSUEL", "ANNUEL")


def _entier_env(nom: str, minimum: int) -> int | None:
    """Surcharge entière optionnelle, validée strictement."""
    brut = os.environ.get(nom)
    if brut is None or not brut.strip():
        return None
    try:
        valeur = int(brut)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"{nom} doit être un entier supérieur ou égal à {minimum}."
        ) from exc
    if valeur < minimum:
        raise ValueError(
            f"{nom} doit être un entier supérieur ou égal à {minimum}."
        )
    return valeur


def est_abonnement_actif(abonnement: Subscription | None, maintenant=None) -> bool:
    """Une date de fin passée invalide l'abonnement même si `actif` est vrai."""
    if abonnement is None or not abonnement.actif:
        return False
    maintenant = maintenant or timezone.now()
    if abonnement.date_fin is not None and abonnement.date_fin <= maintenant:
        return False
    return True


def _prix_du_role(parametres: ParametresPlateforme, role: str) -> tuple[int, int]:
    """(prix mensuel, prix annuel) pour le rôle demandé.

    Les surcharges d'environnement spécifiques au rôle priment sur les
    surcharges génériques, elles-mêmes prioritaires sur les valeurs en base.
    """
    if role == Role.ADMIN_TONTINE:
        defaut_mensuel = parametres.prix_admin_mensuel_fcfa
        defaut_annuel = parametres.prix_admin_annuel_fcfa
        noms_mensuel = ("PRIX_ADMIN_MENSUEL_FCFA", "PRIX_STANDARD_FCFA")
        noms_annuel = ("PRIX_ADMIN_ANNUEL_FCFA", "PRIX_PREMIUM_FCFA")
    elif role == Role.MEMBER:
        defaut_mensuel = parametres.prix_member_mensuel_fcfa
        defaut_annuel = parametres.prix_member_annuel_fcfa
        noms_mensuel = ("PRIX_MEMBER_MENSUEL_FCFA", "PRIX_STANDARD_FCFA")
        noms_annuel = ("PRIX_MEMBER_ANNUEL_FCFA", "PRIX_PREMIUM_FCFA")
    else:
        return 0, 0

    mensuel = defaut_mensuel
    for nom in noms_mensuel:
        surcharge = _entier_env(nom, 0)
        if surcharge is not None:
            mensuel = surcharge
            break
    annuel = defaut_annuel
    for nom in noms_annuel:
        surcharge = _entier_env(nom, 0)
        if surcharge is not None:
            annuel = surcharge
            break
    return mensuel, annuel


def _limite_du_role(parametres: ParametresPlateforme, role: str) -> int:
    if role == Role.ADMIN_TONTINE:
        surcharge = _entier_env("LIMITE_TONTINES_ADMIN", 0)
        return (
            parametres.limite_tontines_admin if surcharge is None else surcharge
        )
    if role == Role.MEMBER:
        surcharge = _entier_env("LIMITE_TONTINES_MEMBER", 0)
        return (
            parametres.limite_tontines_member if surcharge is None else surcharge
        )
    return 0


def lire_parametres_abonnements(role: str | None = None) -> dict:
    """Grille tarifaire effective, en entiers FCFA, adaptée au rôle.

    Les six champs historiques (`prixStandardFcfa`, `prixPremiumFcfa`,
    `limiteTontinesGratuites`, `limiteTontinesStandard`, `dureeEssaiJours`,
    `dureeAbonnementJours`) restent toujours présents.
    """
    parametres = ParametresPlateforme.charger()
    role = role or Role.MEMBER
    prix_mensuel, prix_annuel = _prix_du_role(parametres, role)
    limite = _limite_du_role(parametres, role)
    prix_member_mensuel, prix_member_annuel = _prix_du_role(
        parametres, Role.MEMBER
    )
    prix_admin_mensuel, prix_admin_annuel = _prix_du_role(
        parametres, Role.ADMIN_TONTINE
    )
    duree_essai = _entier_env("DUREE_ESSAI_JOURS", 1)
    duree_abonnement = _entier_env("DUREE_ABONNEMENT_JOURS", 1)
    if duree_essai is None:
        duree_essai = parametres.duree_essai_jours
    if duree_abonnement is None:
        duree_abonnement = parametres.duree_abonnement_jours

    limites_par_role = {
        "MEMBER": {
            "essaiJours": duree_essai,
            "limiteTontines": _limite_du_role(parametres, Role.MEMBER),
            "prixMensuel": prix_member_mensuel,
            "prixAnnuel": prix_member_annuel,
        },
        "ADMIN_TONTINE": {
            "essaiJours": duree_essai,
            "limiteTontines": _limite_du_role(parametres, Role.ADMIN_TONTINE),
            "prixMensuel": prix_admin_mensuel,
            "prixAnnuel": prix_admin_annuel,
        },
        "SUPER_ADMIN": {
            "essaiJours": 0,
            "limiteTontines": None,
            "prixMensuel": 0,
            "prixAnnuel": 0,
        },
    }

    plans = [
        {
            "plan": PlanAbonnement.GRATUIT,
            "libelle": "Essai gratuit",
            "prixMensuel": 0,
            "prixAnnuel": 0,
            "dureeEssaiJours": duree_essai,
            "dureeJours": duree_essai,
            "limiteTontines": limite,
        },
        {
            "plan": PlanAbonnement.STANDARD,
            "libelle": "Standard (mensuel)",
            "prixMensuel": prix_mensuel,
            "prixAnnuel": prix_annuel,
            "dureeEssaiJours": 0,
            "dureeJours": duree_abonnement,
            "limiteTontines": None,
        },
        {
            "plan": PlanAbonnement.PREMIUM,
            "libelle": "Premium (annuel)",
            "prixMensuel": prix_mensuel,
            "prixAnnuel": prix_annuel,
            "dureeEssaiJours": 0,
            "dureeJours": 365,
            "limiteTontines": None,
        },
    ]

    return {
        # Champs historiques obligatoires pour le frontend actuel.
        "prixStandardFcfa": prix_mensuel,
        "prixPremiumFcfa": prix_annuel,
        "limiteTontinesGratuites": limite,
        "limiteTontinesStandard": limite,
        "dureeEssaiJours": duree_essai,
        "dureeAbonnementJours": duree_abonnement,
        # Champs additionnels (sans casser le frontend).
        "prixAnnuelStandardFcfa": prix_annuel,
        "prixAnnuelPremiumFcfa": prix_annuel,
        "plans": plans,
        "limitesParRole": limites_par_role,
    }


def serialiser_abonnement(abonnement: Subscription | None, maintenant=None) -> dict:
    """Forme `Subscription` (§ 2.11), avec `actif` recalculé."""
    maintenant = maintenant or timezone.now()
    if abonnement is None:
        return {
            "id": "gratuit",
            "userId": None,
            "plan": PlanAbonnement.GRATUIT,
            "prixMensuel": 0,
            "dateDebut": maintenant,
            "dateFin": None,
            "actif": True,
            "enEssai": False,
        }

    actif = est_abonnement_actif(abonnement, maintenant)
    return {
        "id": str(abonnement.pk),
        "userId": str(abonnement.user_id),
        "plan": abonnement.plan,
        "prixMensuel": abonnement.prix_mensuel,
        "dateDebut": abonnement.date_debut,
        "dateFin": abonnement.date_fin,
        "actif": actif,
        "enEssai": bool(abonnement.en_essai and actif),
    }


def obtenir_abonnement(utilisateur) -> dict:
    """Abonnement de l'utilisateur connecté, synthétique s'il n'existe pas."""
    abonnement = Subscription.objects.filter(user_id=utilisateur.pk).first()
    donnees = serialiser_abonnement(abonnement)
    if abonnement is None:
        donnees["userId"] = str(utilisateur.pk)
    return donnees


def changer_plan(
    utilisateur, plan: str, periodicite: str | None = None
) -> dict:
    """Change le plan sous verrou, avec un seul essai gratuit par utilisateur."""
    if utilisateur.role == Role.MEMBER:
        raise PermissionDenied(
            "Seuls les administrateurs de tontine peuvent souscrire à un "
            "abonnement."
        )
    if plan not in PlanAbonnement.values:
        raise RequeteInvalide("Plan d'abonnement invalide.")

    if periodicite is None:
        periodicite = (
            "ANNUEL" if plan == PlanAbonnement.PREMIUM else "MENSUEL"
        )
    if periodicite not in PERIODICITES:
        raise RequeteInvalide("Périodicité invalide.")

    parametres = ParametresPlateforme.charger()
    maintenant = timezone.now()

    with transaction.atomic():
        # Sérialise les changements de plan d'un même utilisateur, y compris
        # la toute première souscription (aucune ligne à verrouiller).
        with connection.cursor() as curseur:
            curseur.execute(
                "SELECT pg_advisory_xact_lock(hashtext(%s))",
                [f"abonnement_{utilisateur.pk}"],
            )

        existant = (
            Subscription.objects.select_for_update()
            .filter(user_id=utilisateur.pk)
            .first()
        )

        if utilisateur.role == Role.SUPER_ADMIN:
            plan_effectif = PlanAbonnement.GRATUIT
            prix = 0
            date_fin = None
            en_essai = False
        elif plan == PlanAbonnement.GRATUIT:
            plan_effectif = PlanAbonnement.GRATUIT
            prix = 0
            date_fin = None
            en_essai = False
        else:
            plan_effectif = plan
            essai_en_cours = bool(
                existant
                and existant.en_essai
                and est_abonnement_actif(existant, maintenant)
            )
            if essai_en_cours:
                # Changement de formule pendant l'essai : l'essai continue,
                # il n'est ni consommé une seconde fois ni repayé.
                prix = 0
                date_fin = existant.date_fin
                en_essai = True
            elif existant is not None and existant.a_utilise_essai:
                raise Conflit(
                    "L'essai gratuit a déjà été utilisé. Le paiement réel d'un "
                    "abonnement n'est pas disponible dans cette version."
                )
            else:
                prix = 0
                date_fin = maintenant + timedelta(
                    days=parametres.duree_essai_jours
                )
                en_essai = True
            # Le prix effectif n'est pas débité tant que les paiements réels
            # d'abonnement ne sont pas disponibles : la période d'essai est la
            # seule voie d'accès à une formule payante dans cette version.

        if existant is None:
            abonnement = Subscription.objects.create(
                user_id=utilisateur.pk,
                plan=plan_effectif,
                prix_mensuel=prix,
                date_debut=maintenant,
                date_fin=date_fin,
                actif=True,
                a_utilise_essai=en_essai,
                en_essai=en_essai,
            )
        else:
            abonnement = existant
            abonnement.plan = plan_effectif
            abonnement.prix_mensuel = prix
            abonnement.date_debut = maintenant
            abonnement.date_fin = date_fin
            abonnement.actif = True
            abonnement.a_utilise_essai = bool(existant.a_utilise_essai or en_essai)
            abonnement.en_essai = en_essai
            abonnement.save(
                update_fields=[
                    "plan",
                    "prix_mensuel",
                    "date_debut",
                    "date_fin",
                    "actif",
                    "a_utilise_essai",
                    "en_essai",
                ]
            )

    journaliser(
        "ABONNEMENT_CHANGÉ",
        abonnement.pk,
        utilisateur.pk,
        {
            "plan": abonnement.plan,
            "prixMensuel": abonnement.prix_mensuel,
            "enEssai": abonnement.en_essai,
            "periodicite": periodicite,
            "referenceExterne": None,
        },
    )
    return serialiser_abonnement(abonnement)


def renouveler(utilisateur) -> dict:
    """Refuse tout renouvellement sans confirmation de paiement externe."""
    abonnement = Subscription.objects.filter(user_id=utilisateur.pk).first()
    if abonnement is None:
        raise NotFound("Aucun abonnement trouvé.")
    if abonnement.plan == PlanAbonnement.GRATUIT:
        raise RequeteInvalide("Le plan gratuit n’a pas besoin d’être renouvelé.")
    raise RequeteInvalide(
        "Le renouvellement nécessite un paiement confirmé par une passerelle "
        "réelle."
    )


def annuler(utilisateur) -> dict:
    """Annule l'abonnement : `actif = false`, fin immédiate, essai terminé."""
    with transaction.atomic():
        abonnement = (
            Subscription.objects.select_for_update()
            .filter(user_id=utilisateur.pk)
            .first()
        )
        if abonnement is None:
            raise NotFound("Aucun abonnement trouvé.")

        abonnement.actif = False
        abonnement.date_fin = timezone.now()
        abonnement.en_essai = False
        abonnement.save(
            update_fields=["actif", "date_fin", "en_essai"]
        )

    journaliser(
        "ABONNEMENT_ANNULÉ",
        abonnement.pk,
        utilisateur.pk,
        {"plan": abonnement.plan},
    )
    return serialiser_abonnement(abonnement)


def peut_rejoindre_tontine(utilisateur) -> bool:
    """Contrôle serveur de l'adhésion à une nouvelle tontine.

    - SUPER_ADMIN : toujours autorisé ;
    - aucune ligne d'abonnement : abonnement synthétique GRATUIT actif ;
    - abonnement expiré ou inactif : adhésion refusée (les tontines en cours
      continuent, seules les nouvelles adhésions sont bloquées).
    """
    if utilisateur.role == Role.SUPER_ADMIN:
        return True
    abonnement = Subscription.objects.filter(user_id=utilisateur.pk).first()
    if abonnement is None:
        return True
    return est_abonnement_actif(abonnement)


def peut_creer_tontine(utilisateur) -> bool:
    """Contrôle serveur de la limite de création.

    - SUPER_ADMIN : toujours autorisé, sans abonnement ;
    - aucun abonnement ou abonnement expiré : refus ;
    - essai gratuit (`enEssai`) ou plan `GRATUIT` : limite 2 tontines pour un
      MEMBER, 3 pour un ADMIN_TONTINE ;
    - formules payantes (`STANDARD` mensuelle, `PREMIUM` annuelle) hors essai :
      création illimitée.
    """
    if utilisateur.role == Role.SUPER_ADMIN:
        return True

    abonnement = Subscription.objects.filter(user_id=utilisateur.pk).first()
    if not est_abonnement_actif(abonnement):
        return False

    if (
        abonnement.plan in {PlanAbonnement.STANDARD, PlanAbonnement.PREMIUM}
        and not abonnement.en_essai
    ):
        return True

    parametres = ParametresPlateforme.charger()
    if utilisateur.role == Role.ADMIN_TONTINE:
        limite = parametres.limite_tontines_admin
    else:
        limite = parametres.limite_tontines_member
    return Tontine.objects.filter(createur_id=utilisateur.pk).count() < limite
