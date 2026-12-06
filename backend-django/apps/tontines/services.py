"""Règles métier des tontines (phase 4).

Portage de `backend/src/tontines/tontines.service.ts` : découverte, création
(atomique avec la participation du créateur), demandes d'adhésion, traitement
par le propriétaire, membres, exclusion et démarrage avec tirage au sort.

Les écritures sensibles sont atomiques et, quand une capacité peut changer en
parallèle, la tontine est verrouillée avec `select_for_update()` (PostgreSQL).
"""

import secrets

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, F, Max, Prefetch, Q
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.accounts.models import Role, User
from apps.audit.services import journaliser
from apps.core.api_errors import Conflit, RequeteInvalide
from apps.core.dates import demain_utc, prochain_jour
from apps.core.models import ParametresPlateforme
from apps.notifications.models import TypeNotification
from apps.notifications.services import creer_notification
from apps.subscriptions.services import peut_creer_tontine, peut_rejoindre_tontine
from apps.tontines.models import (
    DemandeAdhesion,
    JourSemaine,
    MemberStatus,
    StatutDemandeAdhesion,
    Tontine,
    TontineFrequency,
    TontineMember,
    TontineStatus,
    TontineType,
)
from apps.tontines.serializers import en_iso, serialiser_demande


def _obtenir_tontine(tontine_id):
    try:
        return (
            Tontine.objects.select_related("createur")
            .filter(pk=tontine_id)
            .first()
        )
    except (ValidationError, ValueError, TypeError):
        return None


def _obtenir_utilisateur(user_id):
    try:
        return User.objects.filter(pk=user_id).first()
    except (ValidationError, ValueError, TypeError):
        return None


def _obtenir_demande(demande_id):
    try:
        return (
            DemandeAdhesion.objects.select_related("tontine", "user")
            .filter(pk=demande_id)
            .first()
        )
    except (ValidationError, ValueError, TypeError):
        return None


def _generer_code_invitation() -> str:
    """8 caractères hexadécimaux majuscules, unique en base."""
    for _ in range(16):
        code = secrets.token_hex(4).upper()
        if not Tontine.objects.filter(code_invitation=code).exists():
            return code
    raise RuntimeError("Impossible de générer un code d'invitation unique.")


def _message_demande_traitee(demande: DemandeAdhesion) -> str:
    libelle = (
        "acceptée"
        if demande.statut == StatutDemandeAdhesion.ACCEPTEE
        else "refusée"
    )
    date_traitement = (
        f" le {demande.traitee_at.date().isoformat()}"
        if demande.traitee_at
        else ""
    )
    return (
        f"Cette demande a déjà été {libelle}{date_traitement}. "
        "Elle n'est plus modifiable."
    )


def lister():
    """Tontines en recrutement, pour la découverte."""
    return (
        Tontine.objects.filter(statut=TontineStatus.EN_ATTENTE)
        .select_related("createur")
        .annotate(nombre_membres=Count("membres", distinct=True))
        .order_by("-created_at")
    )


def mes_tontines_admin(createur_id):
    """Tontines créées par un administrateur, avec demandes en attente."""
    membres = (
        TontineMember.objects.select_related("user")
        .order_by("ordre_passage")
    )
    demandes = (
        DemandeAdhesion.objects.filter(
            statut=StatutDemandeAdhesion.EN_ATTENTE
        )
        .select_related("user")
        .order_by("created_at")
    )
    return (
        Tontine.objects.filter(createur_id=createur_id)
        .select_related("createur")
        .annotate(
            nombre_membres=Count("membres", distinct=True),
            nombre_demandes=Count(
                "demandes_adhesion",
                filter=Q(
                    demandes_adhesion__statut=StatutDemandeAdhesion.EN_ATTENTE
                ),
                distinct=True,
            ),
        )
        .prefetch_related(
            Prefetch("membres", queryset=membres),
            Prefetch("demandes_adhesion", queryset=demandes),
        )
        .order_by("-created_at")
    )


def creer(createur_id, donnees):
    """Crée la tontine et la participation du créateur dans la même transaction."""
    createur = _obtenir_utilisateur(createur_id)
    if createur is None:
        raise NotFound("Utilisateur introuvable.")

    if createur.role == Role.MEMBER:
        raise PermissionDenied(
            "Seuls les administrateurs de tontine peuvent créer une tontine. "
            "Utilisez « Devenir Admin » pour continuer."
        )
    if createur.role not in {Role.ADMIN_TONTINE, Role.SUPER_ADMIN}:
        raise PermissionDenied("Rôle insuffisant pour créer une tontine.")

    # Le SUPER_ADMIN n'est pas soumis aux limites d'abonnement.
    if createur.role != Role.SUPER_ADMIN and not peut_creer_tontine(createur):
        raise PermissionDenied(
            "Limite d'abonnement atteinte : changez de plan pour créer une "
            "nouvelle tontine."
        )

    parametres = ParametresPlateforme.charger()
    code_invitation = _generer_code_invitation()

    with transaction.atomic():
        tontine = Tontine.objects.create(
            nom=donnees["nom"],
            description=donnees.get("description"),
            type=donnees.get("type") or TontineType.CLASSIQUE,
            montant_cotisation=donnees["montantCotisation"],
            # Une cotisation par semaine, au jour choisi : la fréquence n'est
            # pas décidée par le client.
            frequence=TontineFrequency.HEBDOMADAIRE,
            jour_cotisation=donnees.get("jourCotisation", JourSemaine.LUNDI),
            nombre_max_membres=donnees["nombreMaxMembres"],
            taux_commission_points_base=parametres.taux_commission_points_base,
            createur=createur,
            code_invitation=code_invitation,
        )
        TontineMember.objects.create(
            tontine=tontine,
            user=createur,
            ordre_passage=1,
            statut=MemberStatus.ACTIF,
        )

    journaliser(
        "TONTINE_CREEE",
        tontine.pk,
        createur.pk,
        {"nom": tontine.nom, "codeInvitation": code_invitation},
    )
    return tontine


def rejoindre_par_code(code_invitation: str, user_id):
    """Soumet une demande à partir du code d'invitation."""
    code = (code_invitation or "").strip().upper()
    tontine = (
        Tontine.objects.select_related("createur")
        .filter(code_invitation=code)
        .first()
    )
    if tontine is None:
        raise NotFound("Code d'invitation invalide.")
    return soumettre_demande(tontine, user_id)


def rejoindre(tontine_id, user_id):
    """Soumet une demande à partir de l'identifiant de la tontine."""
    tontine = _obtenir_tontine(tontine_id)
    if tontine is None:
        raise NotFound("Tontine introuvable.")
    return soumettre_demande(tontine, user_id)


def soumettre_demande(tontine, user_id):
    """Crée une DEMANDE d'adhésion (aucune inscription directe)."""
    utilisateur = _obtenir_utilisateur(user_id)
    if utilisateur is None:
        raise NotFound("Utilisateur introuvable.")

    if not peut_rejoindre_tontine(utilisateur):
        raise PermissionDenied(
            "Votre abonnement a expiré : l’adhésion à une nouvelle tontine "
            "est refusée."
        )

    if tontine.statut != TontineStatus.EN_ATTENTE:
        raise RequeteInvalide(
            "Cette tontine a déjà démarré ou est terminée, impossible de "
            "demander à la rejoindre."
        )

    if (
        TontineMember.objects.filter(tontine=tontine).count()
        >= tontine.nombre_max_membres
    ):
        raise RequeteInvalide("Cette tontine est complète.")

    if tontine.createur_id == utilisateur.pk:
        raise RequeteInvalide(
            "Vous êtes le créateur de cette tontine : vous êtes déjà membre et "
            "participez au tirage. Aucune demande d’adhésion n’est nécessaire."
        )

    if TontineMember.objects.filter(
        tontine=tontine, user=utilisateur
    ).exists():
        raise Conflit("Vous êtes déjà inscrit(e) dans cette tontine.")

    if DemandeAdhesion.objects.filter(
        tontine=tontine,
        user=utilisateur,
        statut=StatutDemandeAdhesion.EN_ATTENTE,
    ).exists():
        raise Conflit("Votre demande est déjà en attente de validation.")

    demande = DemandeAdhesion.objects.create(
        tontine=tontine,
        user=utilisateur,
    )
    creer_notification(
        tontine.createur_id,
        "Nouvelle demande d’adhésion",
        f"Un membre souhaite rejoindre « {tontine.nom} ». Acceptez ou refusez "
        "sa demande depuis la gestion des tontines.",
        TypeNotification.INFO,
        (
            "/admin-tontines?tontineId="
            f"{tontine.pk}&demandeId={demande.pk}"
        ),
    )

    return {
        "message": "Demande envoyée à l’administrateur de la tontine.",
        "demandeId": str(demande.pk),
        "statut": demande.statut,
        "tontineId": str(tontine.pk),
    }


def lire_demande(demande_id, admin_id):
    """Ouvre une demande : seul le créateur de la tontine y a accès."""
    demande = _obtenir_demande(demande_id)
    if demande is None:
        raise NotFound("Demande introuvable.")
    verifier_propriete(demande.tontine, admin_id)

    deja_traitee = demande.statut != StatutDemandeAdhesion.EN_ATTENTE
    if deja_traitee:
        message = _message_demande_traitee(demande)
    else:
        message = (
            f"Demande en attente pour « {demande.tontine.nom} ». "
            "Vous pouvez l'accepter ou la refuser."
        )

    donnees = serialiser_demande(demande, avec_tontine=True)
    donnees["dejaTraitee"] = deja_traitee
    donnees["message"] = message
    return donnees


def lister_demandes(tontine_id, admin_id):
    """Toutes les demandes d'une tontine, pour son propriétaire."""
    tontine = _obtenir_tontine(tontine_id)
    if tontine is None:
        raise NotFound("Tontine introuvable.")
    # Aucun contournement SUPER_ADMIN ici : le propriétaire uniquement.
    verifier_propriete(tontine, admin_id)

    return (
        DemandeAdhesion.objects.filter(tontine=tontine)
        .select_related("user")
        .order_by("-created_at")
    )


def repondre_demande(demande_id, admin_id, accepter: bool, motif_refus=None):
    """Accepte ou refuse une demande sous verrou, puis notifie le demandeur."""
    # Lecture légère pour connaître la tontine, puis verrou tontine -> demande
    # (ordre constant avec l'exclusion, pour éviter les interblocages).
    demande = _obtenir_demande(demande_id)
    if demande is None:
        raise NotFound("Demande introuvable.")

    motif = (motif_refus or "").strip() or None

    with transaction.atomic():
        tontine = (
            Tontine.objects.select_for_update()
            .filter(pk=demande.tontine_id)
            .first()
        )
        if tontine is None:
            raise NotFound("Tontine introuvable.")
        verifier_propriete(tontine, admin_id)

        demande = (
            DemandeAdhesion.objects.select_for_update()
            .select_related("user")
            .filter(pk=demande.pk)
            .first()
        )
        if demande is None:
            raise NotFound("Demande introuvable.")

        if demande.statut != StatutDemandeAdhesion.EN_ATTENTE:
            raise Conflit(_message_demande_traitee(demande))

        if not accepter:
            demande.statut = StatutDemandeAdhesion.REFUSEE
            demande.motif_refus = motif
            demande.traitee_at = timezone.now()
            demande.traitee_par_id = admin_id
            demande.save(
                update_fields=[
                    "statut",
                    "motif_refus",
                    "traitee_at",
                    "traitee_par",
                ]
            )
            accepte = False
        else:
            if tontine.statut != TontineStatus.EN_ATTENTE:
                raise RequeteInvalide(
                    "La tontine a déjà démarré : la demande ne peut plus être "
                    "acceptée."
                )

            membres = TontineMember.objects.filter(tontine=tontine)
            if membres.count() >= tontine.nombre_max_membres:
                raise RequeteInvalide("Cette tontine est complète.")
            if membres.filter(user_id=demande.user_id).exists():
                raise Conflit(
                    "Cet utilisateur est déjà membre de la tontine."
                )

            prochain_ordre = (
                membres.aggregate(Max("ordre_passage"))[
                    "ordre_passage__max"
                ]
                or 0
            ) + 1
            TontineMember.objects.create(
                tontine=tontine,
                user_id=demande.user_id,
                ordre_passage=prochain_ordre,
            )
            demande.statut = StatutDemandeAdhesion.ACCEPTEE
            demande.traitee_at = timezone.now()
            demande.traitee_par_id = admin_id
            demande.save(
                update_fields=["statut", "traitee_at", "traitee_par"]
            )
            accepte = True

    if accepte:
        creer_notification(
            demande.user_id,
            "Demande acceptée",
            f"Votre demande pour rejoindre « {tontine.nom} » a été acceptée.",
            TypeNotification.SUCCESS,
        )
    else:
        message = (
            f"Votre demande pour rejoindre « {tontine.nom} » a été refusée."
        )
        if motif:
            message += f" Motif : {motif}"
        creer_notification(
            demande.user_id,
            "Demande refusée",
            message,
            TypeNotification.WARNING,
        )

    resultat = {
        "message": (
            "Demande acceptée : le membre a rejoint la tontine."
            if accepte
            else "Demande refusée."
        ),
        "accepte": accepte,
        "userId": str(demande.user_id),
        "nomTontine": tontine.nom,
    }
    if motif:
        resultat["motif"] = motif
    return resultat


def exclure_membre(tontine_id, user_id, admin_id, est_super_admin=False):
    """Exclut un membre ; son net réglé sera remboursé à la clôture."""
    with transaction.atomic():
        tontine = (
            Tontine.objects.select_for_update().filter(pk=tontine_id).first()
        )
        if tontine is None:
            raise NotFound("Tontine introuvable.")
        verifier_propriete(tontine, admin_id, est_super_admin)

        if tontine.statut == TontineStatus.TERMINEE:
            raise RequeteInvalide(
                "Cette tontine est terminée : exclusion impossible."
            )
        if str(tontine.createur_id) == str(user_id):
            raise RequeteInvalide(
                "Le créateur de la tontine ne peut pas être exclu."
            )

        membre = (
            TontineMember.objects.select_for_update()
            .select_related("user")
            .filter(tontine=tontine, user_id=user_id)
            .first()
        )
        if membre is None:
            raise NotFound("Membre introuvable dans cette tontine.")
        if membre.statut == MemberStatus.EXCLU:
            raise Conflit("Ce membre est déjà exclu.")

        membre.statut = MemberStatus.EXCLU
        membre.save(update_fields=["statut"])
        DemandeAdhesion.objects.filter(
            tontine=tontine,
            user_id=user_id,
            statut=StatutDemandeAdhesion.EN_ATTENTE,
        ).update(
            statut=StatutDemandeAdhesion.REFUSEE,
            motif_refus="Membre exclu par l’administrateur.",
            traitee_at=timezone.now(),
            traitee_par_id=admin_id,
        )

    journaliser(
        "MEMBRE_EXCLU",
        membre.pk,
        admin_id,
        {"tontineId": str(tontine.pk), "userId": str(user_id)},
    )
    creer_notification(
        user_id,
        "Exclusion d’une tontine",
        f"Vous avez été exclu de « {tontine.nom} ». Les sommes réglées vous "
        "seront remboursées à la clôture de la tontine.",
        TypeNotification.WARNING,
    )
    return {
        "message": (
            "Membre exclu. Remboursement à la clôture de la tontine."
        )
    }


def ajouter_membre(tontine_id, user_id, admin_id, est_super_admin=False):
    """Ajoute un membre à une tontine encore en recrutement."""
    utilisateur = _obtenir_utilisateur(user_id)
    if utilisateur is None:
        raise NotFound("Utilisateur introuvable.")

    with transaction.atomic():
        tontine = (
            Tontine.objects.select_for_update().filter(pk=tontine_id).first()
        )
        if tontine is None:
            raise NotFound("Tontine introuvable.")
        verifier_propriete(tontine, admin_id, est_super_admin)

        if tontine.statut != TontineStatus.EN_ATTENTE:
            raise RequeteInvalide(
                "Cette tontine a déjà démarré ou est terminée."
            )

        membres = TontineMember.objects.filter(tontine=tontine)
        if membres.count() >= tontine.nombre_max_membres:
            raise RequeteInvalide("Cette tontine est complète.")
        if membres.filter(user=utilisateur).exists():
            raise Conflit("Ce membre est déjà dans la tontine.")

        prochain_ordre = (
            membres.aggregate(Max("ordre_passage"))["ordre_passage__max"] or 0
        ) + 1
        TontineMember.objects.create(
            tontine=tontine,
            user=utilisateur,
            ordre_passage=prochain_ordre,
        )

    return {"message": "Membre ajouté avec succès."}


def rechercher_membres(
    tontine_id, q, admin_id, est_super_admin=False
):
    """Recherche des utilisateurs à ajouter (membres déjà inscrits exclus)."""
    tontine = _obtenir_tontine(tontine_id)
    if tontine is None:
        raise NotFound("Tontine introuvable.")
    verifier_propriete(tontine, admin_id, est_super_admin)

    membres_ids = TontineMember.objects.filter(tontine=tontine).values_list(
        "user_id", flat=True
    )
    utilisateurs = User.objects.exclude(pk__in=membres_ids)

    terme = (q or "").strip()
    if terme:
        utilisateurs = utilisateurs.filter(
            Q(email__icontains=terme)
            | Q(nom__icontains=terme)
            | Q(prenom__icontains=terme)
            | Q(telephone__icontains=terme)
        )

    return [
        {
            "id": str(utilisateur.pk),
            "nom": utilisateur.nom,
            "prenom": utilisateur.prenom,
            "email": utilisateur.email,
            "telephone": utilisateur.telephone,
        }
        for utilisateur in utilisateurs.order_by("email")[:10]
    ]


def verifier_propriete(tontine, admin_id, est_super_admin=False) -> None:
    """Vérifie que l'administrateur donné possède bien cette tontine."""
    if est_super_admin:
        return
    if str(tontine.createur_id) != str(admin_id):
        raise PermissionDenied(
            "Vous n'êtes pas l'administrateur de cette tontine."
        )


def demarrer(tontine_id, admin_id, est_super_admin=False):
    """Démarre la tontine et tire l'ordre de passage au sort."""
    tontine = _obtenir_tontine(tontine_id)
    if tontine is None:
        raise NotFound("Tontine introuvable.")
    verifier_propriete(tontine, admin_id, est_super_admin)

    if (
        TontineMember.objects.filter(tontine=tontine).count()
        < tontine.nombre_max_membres
    ):
        raise RequeteInvalide(
            "Il manque des membres : "
            f"{TontineMember.objects.filter(tontine=tontine).count()}/"
            f"{tontine.nombre_max_membres} inscrits."
        )

    # Le premier tour a lieu au prochain jour de cotisation (au plus tôt
    # demain), à minuit UTC.
    date_debut = prochain_jour(demain_utc(), tontine.jour_cotisation)

    with transaction.atomic():
        tontine = (
            Tontine.objects.select_for_update().filter(pk=tontine.pk).first()
        )
        if tontine is None:
            raise NotFound("Tontine introuvable.")
        verifier_propriete(tontine, admin_id, est_super_admin)

        membres = list(
            TontineMember.objects.select_for_update().filter(tontine=tontine)
        )
        if len(membres) < tontine.nombre_max_membres:
            raise RequeteInvalide(
                "Il manque des membres : "
                f"{len(membres)}/{tontine.nombre_max_membres} inscrits."
            )

        # Fisher-Yates avec une source cryptographique, comme `randomInt`.
        ordre_aleatoire = [membre.pk for membre in membres]
        for i in range(len(ordre_aleatoire) - 1, 0, -1):
            j = secrets.randbelow(i + 1)
            ordre_aleatoire[i], ordre_aleatoire[j] = (
                ordre_aleatoire[j],
                ordre_aleatoire[i],
            )

        # Décalage temporaire au-delà de la capacité maximale : la contrainte
        # unique (tontine, ordre_passage) reste respectée pendant la
        # réattribution, sans jamais violer la contrainte `PositiveIntegerField`.
        decalage = tontine.nombre_max_membres + 1
        for membre_id in ordre_aleatoire:
            TontineMember.objects.filter(pk=membre_id).update(
                ordre_passage=F("ordre_passage") + decalage
            )
        for i, membre_id in enumerate(ordre_aleatoire):
            TontineMember.objects.filter(pk=membre_id).update(
                ordre_passage=i + 1
            )

        tontine.statut = TontineStatus.ACTIVE
        tontine.date_debut = date_debut
        tontine.cycle_actuel = 1
        tontine.save(
            update_fields=[
                "statut",
                "date_debut",
                "cycle_actuel",
                "updated_at",
            ]
        )

    journaliser(
        "TONTINE_DEMARRÉE",
        tontine.pk,
        admin_id,
        {
            "nom": tontine.nom,
            "dateDebut": en_iso(date_debut),
            "jourCotisation": tontine.jour_cotisation,
            "ordrePassageTireAuSort": True,
        },
    )
    return tontine
