"""Comptes utilisateurs, rôles et gouvernance.

Le modèle `User` remplace l'utilisateur Django par défaut : identifiant UUID,
email/telephone uniques et rôle applicatif. Le mot de passe reste haché par
Django (Argon2 en premier, configuré dans `config/settings.py`).

Aucune route HTTP ne peut élever un compte en SUPER_ADMIN : seul le seed ou la
commande `creer_super_admin` y parvient, via
`apps.accounts.services.super_admins`.
"""

import uuid

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.db import models
from django.db.models import Q


class Role(models.TextChoices):
    MEMBER = "MEMBER", "Membre"
    ADMIN_TONTINE = "ADMIN_TONTINE", "Administrateur de tontine"
    SUPER_ADMIN = "SUPER_ADMIN", "Super administrateur"


class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, email, telephone, password=None, **extra_fields):
        if not email:
            raise ValueError("L'adresse email est obligatoire.")
        if not telephone:
            raise ValueError("Le numéro de téléphone est obligatoire.")
        email = self.normalize_email(email).strip().lower()
        extra_fields.setdefault("role", Role.MEMBER)
        utilisateur = self.model(email=email, telephone=telephone, **extra_fields)
        if password:
            utilisateur.set_password(password)
        else:
            utilisateur.set_unusable_password()
        utilisateur.save(using=self._db)
        return utilisateur

    def create_superuser(self, email, telephone, password=None, **extra_fields):
        extra_fields["role"] = Role.SUPER_ADMIN
        extra_fields["est_principal"] = True
        extra_fields["is_staff"] = True
        extra_fields["is_superuser"] = True
        extra_fields["is_verified"] = True
        return self.create_user(email, telephone, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    """Compte de la plateforme.

    `est_principal` est protégé par une contrainte unique partielle : au plus
    un SUPER_ADMIN principal, quel que soit le nombre de lignes.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(unique=True)
    telephone = models.CharField(max_length=20, unique=True)
    nom = models.CharField(max_length=120)
    prenom = models.CharField(max_length=120)
    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.MEMBER,
        db_index=True,
    )
    est_principal = models.BooleanField(default=False)
    is_blocked = models.BooleanField(default=False)
    is_verified = models.BooleanField(default=False)
    avatar_url = models.URLField(max_length=500, null=True, blank=True)
    is_staff = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    # 2FA TOTP obligatoire pour les SUPER_ADMIN. Le secret est généré et
    # activé par la commande `creer_super_admin` (jamais par une route HTTP).
    totp_secret = models.CharField(max_length=64, blank=True, default="")
    totp_actif = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["telephone", "nom", "prenom"]

    class Meta:
        db_table = "users"
        verbose_name = "utilisateur"
        verbose_name_plural = "utilisateurs"
        constraints = [
            models.UniqueConstraint(
                fields=["est_principal"],
                condition=Q(est_principal=True),
                name="unique_super_admin_principal",
            )
        ]

    def __str__(self) -> str:
        return f"{self.prenom} {self.nom} <{self.email}>"

    @property
    def nom_complet(self) -> str:
        return f"{self.prenom} {self.nom}".strip()

    @property
    def est_super_admin(self) -> bool:
        return self.role == Role.SUPER_ADMIN

    @property
    def est_admin_tontine(self) -> bool:
        return self.role == Role.ADMIN_TONTINE


class CodeRecuperation(models.Model):
    """Code de secours 2FA, stocké haché (jamais en clair)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="codes_recuperation",
    )
    code_hash = models.CharField(max_length=128)
    utilise = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "codes_recuperation"
        verbose_name = "code de récupération"
        verbose_name_plural = "codes de récupération"

    def __str__(self) -> str:
        return f"Code de récupération ({self.user.email})"
