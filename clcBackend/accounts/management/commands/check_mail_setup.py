"""Verify the outbound mail settings and (optionally) send test messages.

This does not create mailboxes: info@/support@/billing@ are created at the mail host.  Use this
command after the host and DNS records are set up to prove that Django can send through them.

    python manage.py check_mail_setup
    python manage.py check_mail_setup --send
    python manage.py check_mail_setup --send --to info@clc.tz
"""
from django.conf import settings
from django.core.mail import send_mail
from django.core.management.base import BaseCommand

DEFAULT_TEST_RECIPIENTS = ['info@clc.tz', 'support@clc.tz', 'billing@clc.tz']


def masked(value):
    if not value:
        return '(not set)'
    return value if len(value) <= 4 else value[:2] + '…' + value[-2:]


class Command(BaseCommand):
    help = 'Show the email configuration and optionally send test messages to the CLC mailboxes.'

    def add_arguments(self, parser):
        parser.add_argument('--send', action='store_true', help='Actually send a test email.')
        parser.add_argument('--to', action='append', default=[], help='Extra recipient (repeatable).')

    def handle(self, *args, **options):
        host = getattr(settings, 'EMAIL_HOST', '')
        self.stdout.write(f'EMAIL_HOST: {host or "(not set: emails print to the console)"}')
        self.stdout.write(f'EMAIL_PORT: {getattr(settings, "EMAIL_PORT", "")}')
        self.stdout.write(f'EMAIL_HOST_USER: {masked(getattr(settings, "EMAIL_HOST_USER", ""))}')
        self.stdout.write(f'EMAIL_USE_TLS: {getattr(settings, "EMAIL_USE_TLS", "")}')
        self.stdout.write(f'DEFAULT_FROM_EMAIL: {getattr(settings, "DEFAULT_FROM_EMAIL", "")}')
        self.stdout.write(f'FRONTEND_URL: {getattr(settings, "FRONTEND_URL", "")}')
        if not host:
            self.stdout.write(self.style.WARNING('No EMAIL_HOST: set it in .env before going live.'))

        if not options['send']:
            self.stdout.write(self.style.WARNING('Configuration shown. Add --send to send test messages.'))
            return

        recipients = DEFAULT_TEST_RECIPIENTS + options['to']
        subject = 'CLC platform mail test'
        body = ('This is a test from the CLC platform. If you received it, the mail settings and the '
                'mailbox are working.\n\nHii ni barua ya majaribio kutoka jukwaa la CLC.')
        for address in recipients:
            try:
                send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [address], fail_silently=False)
                self.stdout.write(self.style.SUCCESS(f'Sent: {address}'))
            except Exception as exc:  # show the reason instead of a traceback
                self.stdout.write(self.style.ERROR(f'Failed: {address}: {exc}'))
