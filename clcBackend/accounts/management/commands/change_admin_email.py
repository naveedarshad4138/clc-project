"""Move the existing administrator sign-in to the CLC domain without creating a second account.

The user row is updated in place, so the password, memberships, audit history and any matter
links stay exactly as they are.  Run with ``--dry-run`` first:

    python manage.py change_admin_email --dry-run
    python manage.py change_admin_email
"""
from django.core.management.base import BaseCommand, CommandError

from accounts.models import User

OLD = 'admin.clc@gmail.com'
NEW = 'admin@clc.tz'


class Command(BaseCommand):
    help = f'Change the administrator login from {OLD} to {NEW} on the same account (idempotent).'

    def add_arguments(self, parser):
        parser.add_argument('--from', dest='old', default=OLD, help=f'Current email (default {OLD}).')
        parser.add_argument('--to', dest='new', default=NEW, help=f'New email (default {NEW}).')
        parser.add_argument('--dry-run', action='store_true', help='Show what would change without saving.')

    def handle(self, *args, **options):
        old = options['old'].strip().lower()
        new = options['new'].strip().lower()
        if not old or not new:
            raise CommandError('Both --from and --to must be email addresses.')
        if old == new:
            raise CommandError('--from and --to are the same address.')

        source = User.objects.filter(email__iexact=old).first()
        target = User.objects.filter(email__iexact=new).first()
        if target and source and target.pk != source.pk:
            raise CommandError(f'Both {old} and {new} already exist. Nothing was changed: merge them manually.')
        if source is None:
            if target is not None:
                self.stdout.write(self.style.SUCCESS(f'{new} already exists; the login has been moved. Nothing to do.'))
                return
            raise CommandError(f'No user with email {old}. Check the current login before running this command.')

        memberships = list(source.memberships.select_related('organization').values_list('role', 'organization__name'))
        self.stdout.write(f'Account: {source.full_name} ({source.pk})')
        self.stdout.write(f'  sign-in: {source.email}  ->  {new}')
        self.stdout.write('  password, roles and linked records are kept')
        for role, org in memberships:
            self.stdout.write(f'  role: {role} @ {org}')
        if options['dry_run']:
            self.stdout.write(self.style.WARNING('Dry run: nothing was changed.'))
            return

        source.email = new
        source.save(update_fields=['email', 'updated_at'])
        self.stdout.write(self.style.SUCCESS(f'Done. Sign in with {new} using the existing password.'))
