import secrets

from django.core.management.base import BaseCommand, CommandError

from accounts.models import User


class Command(BaseCommand):
    help = "Give a user a new random password and print it once. Use until invitation emails exist."

    def add_arguments(self, parser):
        parser.add_argument("email")

    def handle(self, *args, email, **opts):
        user = User.objects.filter(email__iexact=email.strip()).first()
        if user is None:
            raise CommandError(f"No user with email {email}.")
        password = secrets.token_urlsafe(14)
        user.set_password(password)
        user.save(update_fields=["password"])
        self.stdout.write(f"New password for {user.email} (shown once): {password}")
