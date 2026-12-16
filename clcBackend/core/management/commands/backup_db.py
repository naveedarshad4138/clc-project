from django.core.management.base import BaseCommand, CommandError

from core import backups


class Command(BaseCommand):
    help = 'Back up the database if the daily backup is due (a timer runs this every minute). --now backs up at once.'

    def add_arguments(self, parser):
        parser.add_argument('--now', action='store_true', help='Make a backup now, whatever the schedule says')

    def handle(self, *args, **opts):
        run = backups.make_backup() if opts['now'] else backups.run_if_due()
        if run is None:
            return
        if not run.ok:
            raise CommandError(f'Backup failed: {run.error}')
        self.stdout.write(f'Backup saved: {run.filename} ({run.size} bytes)')
