# Email and mailbox setup (Milestone 3B)

The application code is ready; the mailboxes and DNS records live at the mail host, not in this repository.
Work through this checklist once with the person who controls the `clc.tz` domain.

## 1. Create the mailboxes at the mail host

Create these on the same mail service that already receives mail for `clc.tz`:

| Mailbox | Used for |
| --- | --- |
| `info@clc.tz` | General enquiries; already shown on the public website |
| `support@clc.tz` | Portal/login support |
| `billing@clc.tz` | Invoices and subscription questions |
| `admin@clc.tz` | The administrator sign-in (replaces `admin.clc@gmail.com`) |

Keep the existing aliases/forwarders if the host uses them. Do not create a second administrator account in the portal.

## 2. DNS records

Ask the mail host for the exact values, then publish:

- `MX` record for `clc.tz` pointing at the mail host.
- `SPF` (`TXT`), e.g. `v=spf1 include:<provider> -all`.
- `DKIM` key supplied by the provider.
- `DMARC` (`TXT` at `_dmarc.clc.tz`), starting with `p=none`, then tightening.

Without SPF/DKIM/DMARC, password-reset and notification mail is likely to be marked as spam.

## 3. Settings in `clcBackend/.env`

Add the provider's SMTP values (keep secrets out of git):

```dotenv
EMAIL_HOST=smtp.example.tz
EMAIL_PORT=587
EMAIL_HOST_USER=no-reply@clc.tz
EMAIL_HOST_PASSWORD=...
EMAIL_USE_TLS=true
DEFAULT_FROM_EMAIL=CLC <no-reply@clc.tz>
APPOINTMENT_NOTIFY_EMAILS=info@clc.tz,support@clc.tz
```

`APPOINTMENT_NOTIFY_EMAILS` is optional: every active CLC Administrator already receives appointment notices.
Add `billing@clc.tz` here later if the billing team wants the same notices.

## 4. Move the administrator sign-in

The command edits the existing user row in place. Password, roles, audit history and matter links are kept;
no duplicate administrator is created. It is safe to run more than once.

```powershell
cd C:\work\CLC-Platform\clcBackend
python manage.py change_admin_email --dry-run
python manage.py change_admin_email
```

The default change is `admin.clc@gmail.com` -> `admin@clc.tz`. Use `--from` / `--to` if the current address differs.

After the change:

1. Sign in with `admin@clc.tz` and the existing password.
2. Run the password-recovery flow and confirm the message arrives at `admin@clc.tz`.
3. Keep `admin.clc@gmail.com` only as a forwarding address if desired; it should no longer be the login.

## 5. Verify delivery

```powershell
python manage.py check_mail_setup
python manage.py check_mail_setup --send
```

The first command prints the effective settings; the second sends a test to `info@`, `support@` and `billing@`.
Add extra recipients with `--to someone@clc.tz`. With no `EMAIL_HOST`, Django prints messages to the console
instead of sending them - that is useful locally but must not be used in production.

## 6. Appointment reminders

Reminders are sent by a management command. The repository has no Celery/beat worker, so schedule this from
the server's cron/Task Scheduler, for example every hour:

```powershell
python manage.py send_appointment_reminders --hours 24
```

It emails the visitor, adds a bell for the assigned advocate and the CLC Admins, and records
`reminder_sent_at` so the same appointment is not reminded twice. Use `--dry-run` to preview.
