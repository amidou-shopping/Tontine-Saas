"""Backend d'authentification qui relit le statut à chaque requête.

La session Django recharge l'utilisateur en base à chaque requête. Ce backend
ajoute le refus des comptes bloqués (`is_blocked`), sans quoi une session
ouverte avant le blocage resterait valide.
"""

from django.contrib.auth.backends import ModelBackend


class TontineModelBackend(ModelBackend):
    def user_can_authenticate(self, user) -> bool:
        return super().user_can_authenticate(user) and not getattr(
            user, "is_blocked", False
        )
