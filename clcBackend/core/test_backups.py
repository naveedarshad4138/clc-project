import os
import shutil
import subprocess
import tempfile
from datetime import datetime, time, timedelta
from pathlib import Path
from unittest import mock

from django.test import TestCase, override_settings

from accounts.models import User
from accounts.services import ensure_admin_membership
from notifications.models import Notification

from . import backups
from .models import BackupRun, BackupSettings


def eat(day, hour, minute=0):
    return datetime(2027, 3, day, hour, minute, tzinfo=backups.TZ)


def fake_dump(cmd, **kw):
    Path(next(a for a in cmd if a.startswith('--file=')).split('=', 1)[1]).write_bytes(b'PGDMP test')


def broken_dump(cmd, **kw):
    raise subprocess.CalledProcessError(1, cmd, stderr='connection refused')


class BackupTests(TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        override = override_settings(BACKUP_DIR=self.dir)
        override.enable()
        self.addCleanup(override.disable)
        patcher = mock.patch.object(backups.subprocess, 'run', side_effect=fake_dump)
        self.dump = patcher.start()
        self.addCleanup(patcher.stop)
        self.boss = User.objects.create_superuser('boss@clc.tz', 'Pw-12345-xyz', full_name='Boss')
        s = BackupSettings.load()
        s.armed_at = eat(1, 12)
        s.save()

    def files(self):
        return sorted(f.name for f in Path(self.dir).iterdir())

    def test_default_is_on_at_four(self):
        s = BackupSettings.load()
        self.assertEqual((s.enabled, s.run_at), (True, time(4, 0)))

    def test_runs_once_at_the_set_time(self):
        self.assertIsNone(backups.run_if_due(eat(1, 13)))  # 04:00 of the 1st was before it was switched on
        self.assertIsNone(backups.run_if_due(eat(2, 3, 59)))
        self.assertTrue(backups.run_if_due(eat(2, 4)).ok)
        self.assertIsNone(backups.run_if_due(eat(2, 4, 1)))
        self.assertEqual(self.files(), ['clc-db-2027-03-02_040000.dump'])
        self.assertFalse(Notification.objects.exists())

    def test_missed_backup_alerts_and_is_made_up(self):
        s = BackupSettings.load()
        self.assertIsNone(backups.alert(s, eat(2, 4, 10)))  # not late yet
        self.assertIn('missed', backups.alert(s, eat(2, 10)))
        self.assertIn('missed', backups.alert(s, eat(3, 4, 5)))  # yesterday's is still missing just after today's time
        self.assertTrue(backups.run_if_due(eat(2, 10)).ok)
        self.assertIsNone(backups.alert(s, eat(2, 10, 1)))
        self.assertEqual(Notification.objects.get().subject, 'Database backup was missed')

    def test_failure_alerts_once_and_retries_without_deleting(self):
        backups.run_if_due(eat(2, 4))
        self.dump.side_effect = broken_dump
        self.assertFalse(backups.run_if_due(eat(3, 4)).ok)
        self.assertIsNone(backups.run_if_due(eat(3, 4, 10)))
        self.assertFalse(backups.run_if_due(eat(3, 4, 31)).ok)
        self.assertIn('connection refused', backups.alert(BackupSettings.load(), eat(3, 4, 32)))
        self.assertEqual(Notification.objects.count(), 1)
        self.assertEqual(self.files(), ['clc-db-2027-03-02_040000.dump'])

    def test_only_three_days_are_kept(self):
        for day, hour in ((2, 4), (3, 4), (4, 4), (4, 15), (5, 4)):
            backups.make_backup(eat(day, hour))
        self.assertEqual(self.files(), ['clc-db-2027-03-03_040000.dump', 'clc-db-2027-03-04_150000.dump', 'clc-db-2027-03-05_040000.dump'])
        self.assertEqual(BackupRun.objects.count(), 5)  # history stays

    def test_switched_off(self):
        BackupSettings.objects.update(enabled=False)
        self.assertIsNone(backups.run_if_due(eat(5, 10)))
        self.assertIsNone(backups.alert(BackupSettings.load(), eat(5, 10)))

    def test_back_up_now(self):
        boss = self.auth('boss@clc.tz')
        run = self.client.post('/api/admin/backups/', **boss).json()['runs'][0]
        self.assertEqual((run['ok'], run['available']), (True, True))
        self.dump.side_effect = broken_dump
        run = self.client.post('/api/admin/backups/', **boss).json()['runs'][0]
        self.assertEqual((run['ok'], len(self.files())), (False, 1))  # the good file stays

    def test_a_dump_being_written_is_not_removed(self):
        part = Path(self.dir) / 'clc-db-2027-03-02_035959.dump.part'
        part.write_bytes(b'')
        backups.make_backup(eat(2, 4))
        self.assertIn(part.name, self.files())
        os.utime(part, (0, 0))  # hours old: left over from a stopped server
        backups.prune()
        self.assertNotIn(part.name, self.files())

    def auth(self, email):
        login = self.client.post('/api/auth/login/', {'email': email, 'password': 'Pw-12345-xyz'}, content_type='application/json').json()
        data = self.client.post('/api/auth/select-role/', {'membership_id': login['memberships'][0]['id']}, content_type='application/json',
                                HTTP_AUTHORIZATION=f"Bearer {login['pick_role_token']}").json()
        return {'HTTP_AUTHORIZATION': f"Bearer {data['access']}"}

    def test_only_the_super_admin_can_see_change_and_download(self):
        other = User.objects.create_user('staff@clc.tz', 'Pw-12345-xyz', full_name='Staff')
        ensure_admin_membership(other)
        run = backups.make_backup(eat(2, 4))
        url = f'/api/admin/backups/{run.id}/download/'
        staff, boss = self.auth('staff@clc.tz'), self.auth('boss@clc.tz')
        for path in ('/api/admin/backups/', url):
            self.assertEqual(self.client.get(path).status_code, 401)
            self.assertEqual(self.client.get(path, **staff).status_code, 403)
        self.assertEqual(self.client.post('/api/admin/backups/', **staff).status_code, 403)

        data = self.client.get('/api/admin/backups/', **boss).json()
        self.assertEqual((data['enabled'], data['time'], data['runs'][0]['available']), (True, '04:00', True))

        def patch(body):
            return self.client.patch('/api/admin/backups/', body, content_type='application/json', **boss)

        self.assertEqual(patch({'time': '25:00'}).status_code, 400)
        self.assertEqual(patch({'enabled': 'yes'}).status_code, 400)
        before = BackupSettings.load().armed_at
        patch({'enabled': True, 'time': '04:00'})
        self.assertEqual(BackupSettings.load().armed_at, before)  # nothing changed
        self.assertEqual(patch({'enabled': False, 'time': '23:30'}).json()['time'], '23:30')

        res = self.client.get(url, **boss)
        self.assertEqual(b''.join(res.streaming_content), b'PGDMP test')
        self.assertIn(run.filename, res['Content-Disposition'])
        (Path(self.dir) / run.filename).unlink()
        self.assertEqual(self.client.get(url, **boss).status_code, 404)
