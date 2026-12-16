"""Send the appointment reminders that are due.

The project has no Celery/beat worker; run this from cron like the existing
``check_expiries`` command, e.g. every hour:

    python manage.py send_appointment_reminders --hours 24
"""
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from appointments import emails
from appointments.models import Appointment, AppointmentStatus
from notifications.services import admin_memberships, bell


class Command(BaseCommand):
    help = 'Email visitors and add portal bells for appointments happening in the next N hours.'

    def add_arguments(self, parser):
        parser.add_argument('--hours', type=int, default=24, help='How far ahead to look (default 24 hours).')
        parser.add_argument('--dry-run', action='store_true', help='Show what would be sent without changing anything.')

    def handle(self, *args, **options):
        now = timezone.now()
        until = now + timedelta(hours=options['hours'])
        due = (Appointment.objects
               .filter(status=AppointmentStatus.SCHEDULED, reminder_sent_at__isnull=True,
                       scheduled_at__gte=now, scheduled_at__lte=until)
               .select_related('advocate__user', 'advocate__organization')
               .order_by('scheduled_at'))

        sent = 0
        for appt in due:
            day, hour = emails.when(appt)
            who = appt.advocate.user.full_name if appt.advocate_id else 'No advocate assigned'
            line = f'{appt.reference} · {appt.full_name} · {day} {hour} · {who}'
            if options['dry_run']:
                self.stdout.write(f'Would remind: {line}')
                continue

            emailed = emails.send_reminder(appt)
            subject = f'Appointment reminder: {appt.reference}'
            body = f'{appt.full_name} · {day} at {hour}'
            if appt.advocate_id:
                bell(appt.advocate, subject, body, 'appointment', appt.id)
            for membership in admin_memberships():
                bell(membership, subject, body, 'appointment', appt.id)
            appt.reminder_sent_at = now
            appt.save(update_fields=['reminder_sent_at'])
            sent += 1
            self.stdout.write(f'Reminded: {line} (email {"sent" if emailed else "FAILED"})')

        self.stdout.write(self.style.SUCCESS(f'{sent} appointment reminder(s) sent.'))
