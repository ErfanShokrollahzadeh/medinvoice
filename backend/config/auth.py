from django.contrib.auth.backends import ModelBackend


class DeploymentBackend(ModelBackend):
    def user_can_authenticate(self, user):
        return (user.username.casefold() not in {"demo_staff", "phase4_staff", "phase4_admin"}
                and super().user_can_authenticate(user))
