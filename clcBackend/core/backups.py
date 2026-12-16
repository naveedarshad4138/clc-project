"""Daily database backup: a pg_dump file on this server's disk, the last 3 days kept.

The clock is `manage.py backup_db`, run every minute by a systemd timer. It only dumps when a backup is due,
so the time can be changed in the portal, and a time missed while the server was down is made up afterwards.
"""
import os
import subprocess
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import connection
from django.utils import timezone

from accounts.models import MemberRole, Membership, MembershipStatus
from notifications.models import Notification, NotifyChannel

from .models import BackupRun, BackupSettings

TZ = ZoneInfo('Africa/Dar_es_Salaam')  # the backup time is set and shown in Tanzania time
KEEP_DAYS = 3
LATE = timedelta(minutes=15)  # still not made this long after its time = missed
RETRY = timedelta(minutes=30)  # wait between attempts after a failure


def folder():
    return Path(settings.BACKUP_DIR)


def last_slot(run_at, now):
    """The latest scheduled moment that is not after `now`."""
    local = now.astimezone(TZ)
    slot = datetime.combine(local.date(), run_at, TZ)
    return slot if slot <= local else slot - timedelta(days=1)


def pending_slot(s, now):
    """The scheduled time (up to `now`) that still has no good backup, or None."""
    if not s.enabled:
        return None
    slot = last_slot(s.run_at, now)
    if slot < s.armed_at or BackupRun.objects.filter(ok=True, started_at__gte=slot).exists():
        return None
    return slot


def when(moment):
    return f'{moment.astimezone(TZ):%d %b %Y %H:%M} (Tanzania time)'


def alert(s, now):
    """Warning for the super admin, or None."""
    slot = pending_slot(s, now)
    tried = slot and BackupRun.objects.filter(started_at__gte=slot).first()
    if tried:  # tried since that time and there is still no good backup
        return f'The database backup of {when(slot)} failed. It is retried every 30 minutes. Reason: {tried.error}'
    missed = pending_slot(s, now - LATE)
    if missed:
        return f'The database backup of {when(missed)} was missed: it has not been made.'
    return None


def prune():
    """Keep one file (the newest) for each of the last KEEP_DAYS days that have a backup; delete all others."""
    kept = set()
    for f in sorted(folder().glob('clc-db-*.dump'), reverse=True):  # the names sort by date and time
        day = f.name[7:17]
        if day in kept or len(kept) == KEEP_DAYS:
            f.unlink(missing_ok=True)
        else:
            kept.add(day)
    for f in folder().glob('*.part'):  # left behind if the server stopped in the middle of a dump
        if time.time() - f.stat().st_mtime > 3600:  # a younger one may be a backup being made right now
            f.unlink(missing_ok=True)


def make_backup(now=None):
    now = now or timezone.now()
    db = connection.settings_dict
    name = f'clc-db-{now.astimezone(TZ):%Y-%m-%d_%H%M%S}.dump'
    part = folder() / f'{name}.part'
    try:
        folder().mkdir(parents=True, exist_ok=True)
        os.chmod(folder(), 0o700)  # the dumps hold everything: readable by the server's own user only
        cmd = [settings.PG_DUMP, '--format=custom', '--no-password', f'--file={part}']
        cmd += [f'--{flag}={db[key]}' for flag, key in (('host', 'HOST'), ('port', 'PORT'), ('username', 'USER')) if db.get(key)]
        subprocess.run(cmd + [db['NAME']], env={**os.environ, 'PGPASSWORD': db.get('PASSWORD') or ''},
                       check=True, capture_output=True, text=True, timeout=600)
        os.chmod(part, 0o600)
        part.replace(folder() / name)
    except (OSError, subprocess.SubprocessError) as e:  # never delete old backups when the new one failed
        part.unlink(missing_ok=True)
        reason = e.stderr if isinstance(e, subprocess.CalledProcessError) else str(e)
        return BackupRun.objects.create(started_at=now, ok=False, error=(reason or str(e)).strip()[:500])
    run = BackupRun.objects.create(started_at=now, ok=True, filename=name, size=(folder() / name).stat().st_size)
    prune()
    return run


def tell_super_admins(subject, body):
    """A line in the bell of every super admin."""
    for m in Membership.objects.filter(role=MemberRole.CLC_ADMIN, status=MembershipStatus.ACTIVE,
                                       user__is_superuser=True, user__is_active=True):
        Notification.objects.create(membership=m, channel=NotifyChannel.IN_APP, subject=subject, body=body, entity_type='database_backup')


def run_if_due(now=None):
    """Back up if a scheduled time is still waiting for one. Returns the attempt, or None when nothing was due."""
    now = now or timezone.now()
    slot = pending_slot(BackupSettings.load(), now)
    if slot is None:
        return None
    last = BackupRun.objects.filter(started_at__gte=slot).first()
    if last and now - last.started_at < RETRY:
        return None
    run = make_backup(now)
    if not run.ok and last is None:  # one alert per scheduled time, not one per retry
        tell_super_admins('Database backup failed', f'The backup of {when(slot)} failed. It is retried every 30 minutes.')
    elif run.ok and now - slot > LATE:
        tell_super_admins('Database backup was missed', f'The backup of {when(slot)} was not made on time. It was made late, on {when(now)}.')
    return run
