# Parité des tests — NestJS (`backend/test`) → Django (`backend-django/tests`)

Ce document clôt la migration vers Django 5 + DRF. Il recense, pour chaque
suite Jest de référence, l'équivalent pytest, les tests ajoutés côté Django et
les écarts **assumés** (règles métier cibles du cahier des charges, base neuve,
paiements réels non branchés).

## Résultat

- Suite complète : **219 tests pytest**, tous verts (`pytest -q`).
- `makemigrations --check --dry-run` : aucune migration manquante.
- `spectacular --validate` : schéma OpenAPI valide, sans avertissement.
- `check --deploy` : aucun problème (0 avertissement).
- `bandit -r apps config` : aucune alerte.
- `pip-audit` : aucune vulnérabilité connue.

## Correspondance suite par suite

### `abonnements.spec.ts` → `tests/test_abonnements.py`

| Test Jest | Équivalent pytest |
| --- | --- |
| lit les valeurs par défaut portées par la migration | `test_grille_cible_pour_un_membre`, `test_grille_cible_pour_un_admin_tontine` |
| applique les surcharges d'environnement (entiers) et refuse un prix décimal | `test_surcharges_entieres_de_la_grille`, `test_prix_decimal_refuse` |
| expose la grille effective via le service (`/subscriptions/plans`) | `test_grille_cible_pour_un_membre`, `test_grille_cible_pour_un_admin_tontine` |
| offre un essai gratuit sans aucun paiement au premier plan payant | `test_changer_plan_offre_un_seul_essai_de_six_mois` |
| refuse l'activation payante après l'essai sans paiement confirmé | `test_essai_deja_utilise_refuse_un_nouveau_plan`, `test_renouveler_refuse_sans_paiement_confirme` |
| n'offre qu'un seul essai et refuse le plan payant suivant | `test_essai_deja_utilise_refuse_un_nouveau_plan` |
| sérialise deux changements concurrents : un seul essai au maximum | `test_serialise_deux_changements_de_plan_concurrents` (2 threads, verrou `pg_advisory_xact_lock`) |
| interdit à un MEMBER de souscrire | `test_changer_plan_est_reserve_aux_admins` |
| bloque la création après expiration, même si `actif` est vrai | `test_abonnement_expire_est_renvoye_inactif`, `test_creation_refusee_pour_membre_sans_abonnement_ou_abonnement_expire` |
| applique la limite configurée du plan STANDARD | **écart de règle** : formule payante = création illimitée côté Django ; `test_formule_payante_leve_la_limite` |
| limite le plan gratuit à une tontine par défaut | **écart de grille** : 2 tontines MEMBER / 3 ADMIN ; `test_creation_limitee_pour_l_essai_gratuit` |
| laisse le plan PREMIUM illimité | `test_formule_payante_leve_la_limite` (STANDARD et PREMIUM illimités) |
| refuse le renouvellement sans paiement confirmé | `test_renouveler_refuse_sans_paiement_confirme` |
| refuse de renouveler le plan gratuit | `test_renouveler_refuse_sans_paiement_confirme` |

Tests Django additionnels : `test_abonnement_synthetique_sans_ligne`,
`test_abonnement_en_essai_actif`, `test_changer_plan_invalide_est_refuse`,
`test_super_admin_reste_gratuit`, `test_annuler_desactive_immediatement`,
`test_abonnement_expire_bloque_l_adhesion_mais_pas_l_absence_de_ligne`.

### `createur-membre.spec.ts` → `tests/test_tontines.py`

| Test Jest | Équivalent pytest |
| --- | --- |
| crée la tontine et le membre ACTIF du créateur dans la même transaction | `test_creation_cree_la_tontine_et_le_membre_createur_atomiquement` |
| refuse au créateur les trois chemins d'adhésion et laisse les autres demander | `test_createur_ne_peut_pas_rejoindre_sa_propre_tontine` |
| compte dans les membres, participe au tirage, cotise et reçoit son tour | `test_creation_cree_la_tontine_et_le_membre_createur_atomiquement`, `test_demarrage_tire_au_sort_et_fixe_la_prochaine_echeance`, `test_preleve_la_commission_arrondie_et_verse_une_seule_fois_la_cagnotte` |
| migration de rattrapage des tontines en attente | `test_rattrapage_createur_membre_complete_les_tontines_en_attente`, `test_rattrapage_createur_membre_attribue_un_rang_libre` (commande `rattraper_createur_membre`) |

### `dates.util.spec.ts` → `tests/test_dates.py`

Correspondance 1:1 (12 tests) : `prochainJour`, `demainUTC`, `minuitUTC`,
`semaineSuivante`, `dateDuTour`, `libelleJour`, y compris les bornes inclusives,
le passage à la semaine suivante et le rejet d'un jour/tour invalide.

### `finances.util.spec.ts` → `tests/test_finances.py`

Correspondance 1:1 (6 tests) : délai de grâce de 24 h, bascule en retard,
absence d'amende avant échéance, amende = 10 % arrondi à l'entier inférieur,
amende distincte de la commission, `calculerArriere` (cotisation + amende +
échéance du tour). Tests Django additionnels : délai de grâce invalide, taux
d'amende aberrant.

### `gouvernance-phase3.spec.ts` → plusieurs fichiers

| Test Jest | Équivalent pytest |
| --- | --- |
| interdit à un MEMBER de créer une tontine | `test_tontines.py::test_creation_refusee_pour_membre_sans_abonnement_ou_abonnement_expire` |
| ne change le rôle qu'après paiement confirmé, jamais en SUPER_ADMIN | `test_passage_admin.py::test_initiation_ne_change_pas_le_role_et_refuse_un_double_paiement`, `test_confirmation_atomique_et_idempotente` ; `test_super_admins.py::test_aucune_fonction_de_promotion_api` |
| crée une demande en attente puis accepte ou refuse | `test_tontines.py::test_rejoindre_par_code_cree_une_demande_et_notifie_le_createur`, `test_accepter_une_demande_ajoute_le_membre_et_notifie`, `test_refuser_une_demande_avec_motif_et_notifier` |
| empêche un membre non autorisé de traiter une demande | `test_tontines.py::test_lire_une_demande_est_reserve_au_createur`, `test_accepter_refuse_une_tontine_demarree` |
| réattribue des rangs uniques de 1 à N (tirage) | `test_tontines.py::test_demarrage_tire_au_sort_et_fixe_la_prochaine_echeance` |
| bloque les paiements d'un exclu et le rembourse une seule fois | `test_regles_financieres.py::test_exclu_est_rembourse_une_seule_fois_a_la_cloture`, `test_tontines.py::test_exclure_un_membre_met_a_jour_demande_audit_et_notification` |
| exige un avertissement puis un délai avant suppression | `test_backoffice.py::test_avertir_suppression_idempotent_et_alias`, `test_suppression_exige_avertissement_delai_et_absence_d_argent` |
| refuse la suppression après le délai si de l'argent est engagé | `test_backoffice.py::test_suppression_refusee_si_argent_engage` |
| supprime après le délai et sans argent engagé, avec audit | `test_backoffice.py::test_suppression_exige_avertissement_delai_et_absence_d_argent` |

### `monetization.util.spec.ts` → `tests/test_money.py`

Correspondance 1:1 (10 tests) : arrondi inférieur FCFA, rejet des montants
négatifs/non finis, commission au taux configuré, arrondi unitaire, distribution
sans commission, rejet d'un montant nul/non entier, rejet d'un taux aberrant,
cagnotte nette pour 4 cotisants, cohérence avec la somme des arrondis, rejet
d'un nombre de cotisants nul. Test additionnel : taux non fini.

### `notifications-adhesion.spec.ts` → `tests/test_tontines.py`

| Test Jest | Équivalent pytest |
| --- | --- |
| pointe vers la bonne tontine et la bonne demande en attente | `test_rejoindre_par_code_cree_une_demande_et_notifie_le_createur` (vérifie `lien` + `tontineId` + `demandeId`) |
| autorise uniquement le créateur à ouvrir la demande | `test_lire_une_demande_est_reserve_au_createur` |
| message clair si la demande est déjà traitée et bloque un second traitement | `test_accepter_une_demande_ajoute_le_membre_et_notifie`, `test_refuser_une_demande_avec_motif_et_notifier` (`dejaTraitee`, message et refus du second traitement) |

### `passage-admin.spec.ts` → `tests/test_passage_admin.py`

Correspondance 1:1 (6 tests) : tarif 1 000 F + surcharge
`FRAIS_PASSAGE_ADMIN`, initiation sans changement de rôle et sans double
paiement, téléphone vérifié obligatoire, confirmation atomique et idempotente,
confirmation refusée pour un autre utilisateur, webhook qui confirme le rôle et
ignore un rejeu. Test additionnel : routes passerelles admin.

### `regles-financieres.spec.ts` → `tests/test_regles_financieres.py`

Correspondance 1:1 (9 tests) : commission 3 % arrondie + versement unique de la
cagnotte, second paiement simultané refusé sans double versement, arriéré qui
bloque le tour courant avec amende unique, aucune amende pendant le délai de
grâce, réactivation après régularisation, `dateDebut` au prochain jour choisi,
rappels veille / jour même / retard. Tests Django additionnels :
`test_toutes_les_cotisations_impayees_sont_analysees` (toutes les impayées, pas
seulement `cycleActuel - 1`) et `test_exclu_est_rembourse...`.

### `signature.util.spec.ts` → `tests/test_signature.py`

Correspondance 1:1 (4 tests) + tests additionnels : corps modifié, timestamp en
millisecondes trop ancien, absence de secret. Vérifie la signature HMAC sur le
corps brut et la recherche du header quel que soit son nom.

### `super-admins.spec.ts` → `tests/test_super_admins.py` + `tests/test_auth.py` + `tests/test_passage_admin.py`

| Test Jest | Équivalent pytest |
| --- | --- |
| compte démo jamais créé hors développement | `test_super_admins.py::test_compte_demo_jamais_cree_hors_developpement` |
| force le rôle MEMBER à l'inscription même avec un champ `role` injecté | `test_auth.py::test_inscription_refuse_les_champs_non_declares`, `test_inscription_repond_le_contrat_et_ne_divulgue_aucun_secret` |
| ne change le rôle qu'après paiement confirmé, jamais en SUPER_ADMIN | `test_passage_admin.py::test_initiation_ne_change_pas_le_role_et_refuse_un_double_paiement`, `test_confirmation_atomique_et_idempotente` |
| n'expose ni route ni méthode de promotion Super-Admin | `test_super_admins.py::test_aucune_fonction_de_promotion_api` |
| rejette tout champ de statut injecté dans un DTO | `test_auth.py::test_inscription_refuse_les_champs_non_declares` + `SerializerStrict` (tests des sérialiseurs) |
| désigne le principal et trace l'action dans AuditLog | `test_super_admins.py::test_designe_le_principal_et_trace_l_action` |
| refuse la 4e création quand le plafond de 3 est atteint | `test_super_admins.py::test_refuse_la_quatrieme_creation_au_plafond_de_trois` |
| sérialise deux créations concurrentes : une seule aboutit | `test_super_admins.py::test_serialise_deux_creations_concurrentes` |
| respecte MAX_SUPER_ADMINS et refuse un second principal | `test_super_admins.py::test_respecte_max_super_admins_et_refuse_un_second_principal` |
| interdit à un autre SUPER_ADMIN de modifier le principal | `test_super_admins.py::test_interdit_a_un_autre_super_admin_de_modifier_le_principal` |
| réserve la suspension/réactivation d'un SUPER_ADMIN au principal | `test_super_admins.py::test_reserve_la_suspension_dun_super_admin_au_principal`, `test_bloquer_un_super_admin_non_principal_par_un_pair_est_refuse` |
| ne peut ni rétrograder le principal ni changer son statut via l'API | `test_super_admins.py::test_principal_non_retrogradable_et_statut_immuable` |

Tests additionnels : `test_max_super_admins_invalide_est_refuse`,
`test_origine_invalide_refusee`, `test_utilisateur_inconnu`,
`test_verifier_gestion_super_admin_messages`, `test_blocage_ne_change_jamais_le_role`.

### `support-contacts.spec.ts` → `tests/test_support_contacts.py`

| Test Jest | Équivalent pytest |
| --- | --- |
| accepte le format international sans `+` et retire un `+` saisi par erreur | `test_normalisation_des_numeros` |
| ignore les numéros invalides ou vides | `test_normalisation_des_numeros`, `test_sans_configuration_la_liste_est_vide` |
| renvoie 3 contacts avec un lien `wa.me` prérempli de l'identifiant | `test_endpoint_construit_les_contacts_et_le_lien_whatsapp`, `test_nom_par_defaut_et_trois_contacts` |
| utilise un nom par défaut si le nom n'est pas configuré | `test_nom_par_defaut_et_trois_contacts` |
| omet les numéros invalides et ne renvoie rien sans configuration | `test_endpoint_construit_les_contacts_et_le_lien_whatsapp`, `test_sans_configuration_la_liste_est_vide` |
| expose les contacts via la route protégée `/member/support-contacts` | `test_support_exige_une_session` + test endpoint authentifié |

## Écarts assumés

1. **Grille d'abonnements** : Jest décrit l'ancienne grille (5 000 / 15 000 F,
   1 / 5 tontines, essai 14 jours). Django applique la grille cible validée :
   500 / 5 000 F pour un MEMBER, 1 500 / 10 000 F pour un ADMIN_TONTINE,
   2 / 3 tontines en essai gratuit, essai de 180 jours, SUPER_ADMIN gratuit et
   illimité. Les assertions n'ont pas été abaissées : elles ciblent la nouvelle
   grille.
2. **Formules payantes** : dans Django, `STANDARD` (mensuel) et `PREMIUM`
   (annuel) lèvent la limite de création. Le test NestJS « limite STANDARD »
   n'a donc pas d'équivalent direct.
3. **Paiements d'abonnement réels** : `changer_plan` n'accorde que l'essai ;
   aucun débit réel n'est simulé. `renouveler` refuse toujours sans paiement
   confirmé par une passerelle réelle. C'est le comportement documenté du
   contrat, pas une régression.
4. **Concurrence des abonnements** : le verrou PostgreSQL
   `pg_advisory_xact_lock` sérialise les changements ; le test fileté
   `test_serialise_deux_changements_de_plan_concurrents` vérifie qu'il n'existe
   qu'un abonnement et une seule fenêtre d'essai. La différence d'assertion avec
   Jest (`enEssai` passe à `false` côté NestJS) vient de l'écart 3 : Django
   conserve l'essai en cours au lieu d'activer une formule non payée.
5. **Migration de rattrapage du créateur-membre** : la base Django reste créée
   neuve, mais la commande idempotente `manage.py rattraper_createur_membre`
   porte le même comportement que la migration Prisma (complète les tontines
   `EN_ATTENTE` au cycle 1, signale les autres sans les modifier) et ses deux
   tests pytest.
6. **Cotisations impayées** : le NestJS ne remontait que `cycleActuel - 1`.
   Django analyse **toutes** les cotisations impayées, de la plus ancienne à la
   plus récente, et n'autorise `peutPayer` que sur la plus ancienne de chaque
   tontine (`test_cotisations_dues_toutes_les_impayees_et_priorite_par_tontine`).
7. **Tâche 8 h** : Celery beat planifie la tâche à 8 h UTC ; la commande
   `manage.py verifier_echeances` sert de repli sans worker. Jest testait le
   cron via le service ; les deux chemins sont couverts côté Django.

## Tests Django sans équivalent Jest (garanties supplémentaires)

- `test_auth.py` : inscription/OTP, session, CSRF, throttling, 2FA
  SUPER_ADMIN, cookies et cycle de connexion.
- `test_csrf.py`, `test_exceptions.py`, `test_sante.py`, `test_securite.py`,
  `test_services.py` : enveloppes d'erreur JSON, routes inconnues, refus du
  slash final, réglages de production, `check --deploy`, PostgreSQL/Redis.
- `test_modeles.py` : UUID, unicité, montants entiers, singleton de paramètres,
  absence de champs monétaires flottants.
- `test_paiements_webhook.py`, `test_payer_api.py` : providers simulés, HMAC,
  anti-replay, paiement en attente/confirmé, routes `/api/member/tontines/:id/payer`.
- `test_member.py` : profil, dashboard (`codeInvitation`, `cycleCourantPaye`,
  `nombreTours`, `arriere` réel, `prochainEcheance`), détail, transactions
  (`tontineNom`), demandes jamais `null`, notifications et cotisations dues.
- `test_backoffice.py` : dashboard/GMV, revenus par jour, pagination et
  recherche utilisateurs, gouvernance, tontines avec `_count`, avertissement
  idempotent, suppression sécurisée, audit.
- `test_notifications_tache.py` : idempotence de la tâche, nom Celery, beat 8 h,
  commande de repli.
- `test_commandes.py` : création CLI du SUPER_ADMIN principal.

## Commandes de vérification

```powershell
cd backend-django
.\.venv\Scripts\python.exe -m pytest -q
$env:DJANGO_SETTINGS_MODULE="config.settings_test"
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py spectacular --file schema.yaml --validate
$env:DJANGO_SETTINGS_MODULE="config.settings"
$env:DJANGO_SECRET_KEY="<clé de 50 caractères minimum>"
$env:DATABASE_URL="postgresql://<user>:<password>@localhost:5433/<base>"
.\.venv\Scripts\python.exe manage.py check --deploy
.\.venv\Scripts\bandit.exe -r apps config -q
.\.venv\Scripts\pip-audit.exe
```
