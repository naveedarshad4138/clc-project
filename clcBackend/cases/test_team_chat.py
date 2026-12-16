from datetime import date, timedelta

from asgiref.sync import sync_to_async
from channels.routing import URLRouter
from channels.testing import WebsocketCommunicator
from django.test import TestCase, TransactionTestCase
from django.urls import path
from django.utils import timezone

from accounts.models import AdvocateProfile, Membership, Organization, User
from cases.consumers import TeamChatConsumer
from cases.models import Case, CaseAssignment, TeamMessage
from clients.models import Client
from core.models import Service
from notifications.models import Notification

PW = 'Pw-12345-xyz'


class ChatFixture:
    def setUp(self):
        self._tokens = {}
        User.objects.create_superuser('boss@clc.tz', PW, full_name='Boss Admin')
        self.firm = Organization.objects.create(type='law_firm', name='PNJ Legal', status='approved')
        self.neema = self.make_member('neema@pnj.co.tz', 'Neema Lyimo', 'advocate', 'R-1')
        self.baraka = self.make_member('baraka@pnj.co.tz', 'Baraka Mushi', 'advocate', 'R-2')
        self.firm_admin = self.make_member('juma@pnj.co.tz', 'Juma Kileo', 'firm_admin')
        client = Client.objects.create(wa_id='255711111111', full_name='John Mushi')
        service = Service.objects.create(code='land', name_sw='Ardhi', name_en='Land / Property')
        self.case = Case.objects.create(reference='CLC/2026/0012', client=client, service=service, region='Geita', status='advocate_assigned',
                                        priority='high', current_firm=self.firm, summary='Boundary dispute')
        CaseAssignment.objects.create(case=self.case, advocate=self.neema, assigned_by=self.firm_admin)
        self.others_case = Case.objects.create(reference='CLC/2026/0020', client=client, service=service, region='Geita', status='advocate_assigned',
                                               priority='high', current_firm=self.firm, summary='Other')
        CaseAssignment.objects.create(case=self.others_case, advocate=self.baraka, assigned_by=self.firm_admin)

    def make_member(self, email, name, role, roll=None):
        user = User.objects.create_user(email, PW, full_name=name)
        if roll:
            AdvocateProfile.objects.create(user=user, roll_number=roll, certificate_expires_on=date.today() + timedelta(days=90), verified_at=timezone.now())
        return Membership.objects.create(user=user, organization=self.firm, role=role, status='active')

    def token(self, email):
        if email not in self._tokens:
            self._tokens[email] = self._login(email)
        return self._tokens[email]

    def _login(self, email):
        login = self.client.post('/api/auth/login/', {'email': email, 'password': PW}, content_type='application/json').json()
        return self.client.post('/api/auth/select-role/', {'membership_id': login['memberships'][0]['id']}, content_type='application/json',
                                HTTP_AUTHORIZATION=f"Bearer {login['pick_role_token']}").json()['access']

    def call(self, method, path, email, body=None):
        kw = {'HTTP_AUTHORIZATION': f'Bearer {self.token(email)}'}
        if method == 'get':
            return self.client.get(path, **kw)
        return self.client.post(path, body or {}, content_type='application/json', **kw)

    def admin(self, method, path, body=None):
        return self.call(method, f'/api/admin/team-chat/{path}', 'boss@clc.tz', body)

    def adv(self, method, email='neema@pnj.co.tz', body=None):
        return self.call(method, '/api/advocate/team-chat/', email, body)


class TeamChatTests(ChatFixture, TestCase):
    """CLC <-> one advocate, private: nobody else can read or write a thread."""

    def test_advocate_writes_and_clc_reads_and_replies(self):
        self.assertEqual(self.adv('post', body={'body': 'Please advise on the boundary case', 'case_id': str(self.case.id)}).status_code, 201)

        rows = {r['name']: r for r in self.admin('get', '').json()}
        self.assertEqual((rows['Neema Lyimo']['unread'], rows['Baraka Mushi']['unread']), (1, 0))
        self.assertEqual(rows['Neema Lyimo']['last_message'], 'Please advise on the boundary case')

        thread = self.admin('get', f'{self.neema.id}/').json()  # opening it reads it
        self.assertEqual([(m['from_clc'], m['body'], m['case_ref']) for m in thread['messages']], [(False, 'Please advise on the boundary case', 'CLC/2026/0012')])
        self.assertEqual({r['name']: r['unread'] for r in self.admin('get', '').json()}['Neema Lyimo'], 0)

        self.admin('post', f'{self.neema.id}/', {'body': 'Visit the plot first'})
        mine = self.adv('get').json()
        self.assertEqual([(m['from_clc'], m['body'], m['seen']) for m in mine['messages']],
                         [(False, 'Please advise on the boundary case', True), (True, 'Visit the plot first', True)])  # she has now read CLC's reply
        self.assertEqual([m['reference'] for m in mine['matters']], ['CLC/2026/0012'])

    def test_threads_are_private(self):
        self.admin('post', f'{self.neema.id}/', {'body': 'Secret for Neema'})
        self.assertEqual(self.adv('get', 'baraka@pnj.co.tz').json()['messages'], [])  # another advocate sees only their own thread
        self.assertEqual(self.adv('get', 'juma@pnj.co.tz').status_code, 403)  # firm admins are not part of it
        self.assertEqual(self.call('get', f'/api/admin/team-chat/{self.neema.id}/', 'neema@pnj.co.tz').status_code, 403)  # advocates cannot use the CLC side
        self.assertEqual(self.client.get('/api/advocate/team-chat/').status_code, 401)

    def test_message_checks(self):
        for body in ({'body': '   '}, {'body': 'x' * 4001}, {'body': 'hi', 'case_id': 'nope'}, {'body': 'hi', 'case_id': str(self.others_case.id)}):
            self.assertEqual(self.adv('post', body=body).status_code, 400, body)  # nothing to say, too long, bad id, a matter that is not hers
        self.assertEqual(TeamMessage.objects.count(), 0)
        self.neema.status = 'suspended'
        self.neema.save()
        self.assertEqual(self.admin('post', f'{self.neema.id}/', {'body': 'hello'}).status_code, 409)


    def bell(self, email):
        return self.call('get', '/api/notifications/', email).json()

    def test_unread_badge_and_bell_follow_the_messages(self):
        self.adv('post', body={'body': 'first'})
        self.adv('post', body={'body': 'second'})
        self.assertEqual(self.call('get', '/api/admin/team-chat/unread/', 'boss@clc.tz').json(), {'unread': 2})
        b = self.bell('boss@clc.tz')
        self.assertEqual((b['unread'], [(i['subject'], i['entity_type'], i['body']) for i in b['items']]),
                         (1, [('New message from Neema Lyimo', 'team_chat', 'second')]))  # one entry per thread, showing the latest
        self.admin('get', f'{self.neema.id}/')  # opening the chat reads it
        self.assertEqual(self.call('get', '/api/admin/team-chat/unread/', 'boss@clc.tz').json(), {'unread': 0})
        self.assertEqual(self.bell('boss@clc.tz')['unread'], 0)

        self.admin('post', f'{self.neema.id}/', {'body': 'reply'})
        self.assertEqual(self.call('get', '/api/advocate/team-chat/unread/', 'neema@pnj.co.tz').json(), {'unread': 1})
        self.assertEqual([i['subject'] for i in self.bell('neema@pnj.co.tz')['items']], ['New message from CLC'])
        self.assertEqual(self.bell('baraka@pnj.co.tz')['items'], [])  # nobody else is told
        self.adv('get')
        self.assertEqual(self.call('get', '/api/advocate/team-chat/unread/', 'neema@pnj.co.tz').json(), {'unread': 0})
        self.assertEqual(self.bell('neema@pnj.co.tz')['unread'], 0)


class BellTests(ChatFixture, TestCase):
    """The portal bell: each role sees only its own in-app notifications."""

    def setUp(self):
        super().setUp()
        for m, subject in ((self.neema, 'A matter was assigned to you'), (self.baraka, 'Not for Neema')):
            Notification.objects.create(membership=m, channel='in_app', subject=subject, body='CLC/2026/0012', entity_type='case', entity_id=self.case.id)
        Notification.objects.create(membership=self.neema, channel='email', subject='An email, not a bell entry')

    def test_bell_lists_only_my_in_app_notifications_and_marks_them_read(self):
        b = self.call('get', '/api/notifications/', 'neema@pnj.co.tz').json()
        self.assertEqual((b['unread'], [i['subject'] for i in b['items']]), (1, ['A matter was assigned to you']))
        self.assertEqual(self.call('post', '/api/notifications/read/', 'neema@pnj.co.tz', {'id': 'nope'}).status_code, 400)
        self.assertEqual(self.call('post', '/api/notifications/read/', 'baraka@pnj.co.tz', {'id': b['items'][0]['id']}).status_code, 204)
        self.assertEqual(self.call('get', '/api/notifications/', 'neema@pnj.co.tz').json()['unread'], 1)  # someone else's click changes nothing for her
        self.assertEqual(self.call('post', '/api/notifications/read/', 'neema@pnj.co.tz', {}).status_code, 204)
        self.assertEqual(self.call('get', '/api/notifications/', 'neema@pnj.co.tz').json()['unread'], 0)
        self.assertEqual(self.call('get', '/api/notifications/', 'juma@pnj.co.tz').status_code, 200)  # every portal role has a bell, firm admins too
        self.assertEqual(self.client.get('/api/notifications/').status_code, 401)


class TeamChatSocketTests(ChatFixture, TransactionTestCase):
    """The live push: only the advocate and CLC Admins are told, and only with a valid portal token."""

    def socket(self, token):
        return WebsocketCommunicator(URLRouter([path('ws/team-chat/', TeamChatConsumer.as_asgi())]), f'/ws/team-chat/?token={token}')

    async def test_only_the_two_sides_hear_a_new_message(self):
        neema, baraka, boss = [self.socket(await sync_to_async(self.token)(e)) for e in ('neema@pnj.co.tz', 'baraka@pnj.co.tz', 'boss@clc.tz')]
        for c in (neema, baraka, boss):
            self.assertTrue((await c.connect())[0])
        for token in (await sync_to_async(self.token)('juma@pnj.co.tz'), 'not-a-token', ''):  # firm admin, garbage, nothing
            self.assertFalse((await self.socket(token).connect())[0])

        await sync_to_async(self.admin)('post', f'{self.neema.id}/', {'body': 'Hello Neema'})
        note = {'type': 'changed', 'advocate': str(self.neema.id)}
        self.assertEqual(await neema.receive_json_from(), note)
        self.assertEqual(await boss.receive_json_from(), note)
        self.assertTrue(await baraka.receive_nothing())  # another advocate hears nothing
        for c in (neema, baraka, boss):
            await c.disconnect()
