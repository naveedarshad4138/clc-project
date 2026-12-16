"""Super admin > Settings: the daily database backup, its history and the dump files."""
import uuid
from datetime import datetime, timedelta

from django.http import FileResponse
from django.utils import timezone
from rest_framework.response import Response

from accounts.permissions import log_staff_action, super_admin_api

from . import backups
from .models import BackupRun, BackupSettings

BACKUP_ENTITY = uuid.uuid5(uuid.NAMESPACE_URL, 'clc/backup-settings')  # the audit trail needs an id for the single settings row


def state():
    s = BackupSettings.load()
    now = timezone.now()
    return {
        'enabled': s.enabled, 'time': f'{s.run_at:%H:%M}', 'keep_days': backups.KEEP_DAYS,
        'next_run': backups.last_slot(s.run_at, now) + timedelta(days=1) if s.enabled else None,
        'alert': backups.alert(s, now),
        'runs': [{'id': str(r.id), 'at': r.started_at, 'ok': r.ok, 'filename': r.filename, 'size': r.size, 'error': r.error,
                  'available': r.ok and (backups.folder() / r.filename).is_file()}
                 for r in BackupRun.objects.all()[:30]],
    }


@super_admin_api(['GET', 'PATCH', 'POST'])
def backup_settings(request):
    """GET: settings and history. PATCH: change the schedule. POST: back up now."""
    if request.method == 'GET':
        return Response(state())
    if request.method == 'POST':
        run = backups.make_backup()  # shortcut: runs inside the request; hand it to the timer if a dump ever takes minutes
        log_staff_action(request, 'database_backup', run.id, 'backup.made_by_hand', {'ok': run.ok})
        return Response(state())
    s = BackupSettings.load()
    enabled, run_at = request.data.get('enabled', s.enabled), s.run_at
    if not isinstance(enabled, bool):
        return Response({'detail': 'Choose on or off.'}, status=400)
    if 'time' in request.data:
        try:
            run_at = datetime.strptime(str(request.data['time']), '%H:%M').time()
        except ValueError:
            return Response({'detail': 'Enter a time like 04:00.'}, status=400)
    if (enabled, run_at) != (s.enabled, s.run_at):  # saving without a change must not hide a missed backup
        s.enabled, s.run_at, s.armed_at = enabled, run_at, timezone.now()
        s.save()
        log_staff_action(request, 'backup_settings', BACKUP_ENTITY, 'backup.settings_changed', {'enabled': enabled, 'time': f'{run_at:%H:%M}'})
    return Response(state())


@super_admin_api(['GET'])
def backup_download(request, run_id):
    run = BackupRun.objects.filter(id=run_id, ok=True).first()
    if run is None or not (backups.folder() / run.filename).is_file():
        return Response({'detail': 'This backup file is no longer kept.'}, status=404)
    log_staff_action(request, 'database_backup', run.id, 'backup.downloaded', {'file': run.filename})
    return FileResponse((backups.folder() / run.filename).open('rb'), as_attachment=True, filename=run.filename)
