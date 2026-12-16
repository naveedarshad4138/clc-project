"""Tests for the separate chat-media endpoints and the inbound recorder."""
import hashlib
import shutil
import tempfile
from datetime import date, timedelta
from unittest import mock

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.models import AdvocateProfile, Membership, Organization, User
from cases.models import Case, CaseAssignment, Document, TeamMessage
from clients.models import Client
from conversations.models import Conversation, ConversationStatus, Message
from core.models import Service

from .api import media_json
from .models import ChatMedia

PW = 'Pw-12345-xyz'


class MediaFixture:
    def setUp(self):
        self._tokens = {}
        self.media = tempfile.mkdtemp()
        override = override_settings(MEDIA_ROOT=self.media)
        override.enable()
        self.addCleanup(override.disable)
        self.addCleanup(shutil.rmtree, self.media, True)

        User.objects.create_superuser('boss@clc.tz', PW, full_name='Boss Admin')
        self.firm = Organization.objects.create(type='law_firm', name='PNJ Legal', status='approved')
        self.neema = self.make_member('neema@pnj.co.tz', 'Neema Lyimo', 'advocate', 'R-1')
        self.baraka = self.make_member('baraka@pnj.co.tz', 'Baraka Mushi', 'advocate', 'R-2')
        self.firm_admin = self.make_member('juma@pnj.co.tz', 'Juma Kileo', 'firm_admin')

        self.client_row = Client.objects.create(wa_id='255711111111', phone_e164='+255711111111', full_name='John Mushi')
        self.service = Service.objects.create(code='land', name_sw='Ardhi', name_en='Land / Property')
        self.conv = Conversation.objects.create(client=self.client_row, status=ConversationStatus.QUEUED,
                                                last_inbound_at=timezone.now())
        Message.objects.create(conversation=self.conv, direction='inbound', sender_type='client', body='Habari',
                               status='received')
        self.case = Case.objects.create(reference='CLC/2026/0012', client=self.client_row, service=self.service,
                                        region='Geita', status='active', priority='high', current_firm=self.firm,
                                        conversation=self.conv, summary='Boundary dispute')
        CaseAssignment.objects.create(case=self.case, advocate=self.neema, assigned_by=self.firm_admin)

    def make_member(self, email, name, role, roll=None):
        user = User.objects.create_user(email, PW, full_name=name)
        if roll:
            AdvocateProfile.objects.create(user=user, roll_number=roll, certificate_expires_on=date.today() + timedelta(days=90),
                                           verified_at=timezone.now())
        return Membership.objects.create(user=user, organization=self.firm, role=role, status='active')

    def token(self, email='boss@clc.tz'):
        if email not in self._tokens:
            login = self.client.post('/api/auth/login/', {'email': email, 'password': PW}, content_type='application/json').json()
            self._tokens[email] = self.client.post(
                '/api/auth/select-role/', {'membership_id': login['memberships'][0]['id']},
                content_type='application/json', HTTP_AUTHORIZATION=f"Bearer {login['pick_role_token']}",
            ).json()['access']
        return self._tokens[email]

    def call(self, method, path, body=None, email='boss@clc.tz', json=True):
        kw = {'HTTP_AUTHORIZATION': f'Bearer {self.token(email)}'}
        if json:
            kw['content_type'] = 'application/json'
        return getattr(self.client, method)(path, body or {}, **kw)

    def file_post(self, path, data, email='boss@clc.tz'):
        return self.client.post(path, data, HTTP_AUTHORIZATION=f'Bearer {self.token(email)}')

    def sent(self, url):
        response = self.client.get(url)
        return response, b''.join(response.streaming_content) if response.streaming else response.content


class AdminMediaTests(MediaFixture, TestCase):
    def test_send_picture_shows_it_in_chat_and_opens_with_a_signed_link(self):
        data = b'\x89PNG\r\n\x1a\n hello'
        with (mock.patch('chatmedia.outbound.upload', return_value='META-1') as upload,
              mock.patch('chatbot.whatsapp.send', return_value='wamid.MEDIA1') as send):
            res = self.file_post(f'/api/chat-media/admin/conversations/{self.conv.id}/send/',
                                 {'file': SimpleUploadedFile('plot.png', data, content_type='image/png'),
                                  'caption': 'See the plot'})
        self.assertEqual(res.status_code, 201, res.content)
        upload.assert_called_once()
        send.assert_called_once_with('255711111111', {'type': 'image', 'image': {'id': 'META-1', 'caption': 'See the plot'}})

        msg = Message.objects.get(provider_message_id='wamid.MEDIA1')
        self.assertEqual((msg.type, msg.body, msg.sender_type, msg.status), ('image', 'See the plot', 'staff', 'sent'))
        media = ChatMedia.objects.get(message=msg)
        self.assertEqual((media.kind, media.size_bytes, media.mime_type), ('image', len(data), 'image/png'))
        self.assertEqual(media.sha256, hashlib.sha256(data).hexdigest())

        row = res.json()['media']
        self.assertEqual(row['kind'], 'image')
        self.assertEqual(res.json()['attachments'][str(msg.id)][0]['file_name'], 'plot.png')
        opened, body = self.sent(row['url'])
        self.assertEqual((opened.status_code, body, opened['Content-Type']), (200, data, 'image/png'))
        self.assertIn('inline', opened['Content-Disposition'])
        attachment, _ = self.sent(row['download_url'])
        self.assertIn('attachment', attachment['Content-Disposition'])
        self.assertEqual(self.client.get(row['url'].replace('sig=', 'sig=bad')).status_code, 404)

        listing = self.call('get', f'/api/chat-media/admin/conversations/{self.conv.id}/').json()
        self.assertEqual(listing['attachments'][str(msg.id)][0]['id'], str(media.id))

    def test_clear_refusals_and_the_24_hour_window(self):
        url = f'/api/chat-media/admin/conversations/{self.conv.id}/send/'
        with mock.patch('chatmedia.outbound.upload') as upload, mock.patch('chatbot.whatsapp.send') as send:
            webm = self.file_post(url, {'file': SimpleUploadedFile('voice.webm', b'abc', content_type='audio/webm')})
            self.assertEqual((webm.status_code, 'WebM' in webm.json()['detail']), (400, True))
            empty = self.file_post(url, {'file': SimpleUploadedFile('empty.pdf', b'', content_type='application/pdf')})
            self.assertEqual((empty.status_code, empty.json()['detail']), (400, 'That file is empty.'))
            big = self.file_post(url, {'file': SimpleUploadedFile('big.png', b'x' * (6 * 1024 * 1024), content_type='image/png')})
            self.assertEqual((big.status_code, '5 MB' in big.json()['detail']), (400, True))
            upload.assert_not_called()
            send.assert_not_called()

            self.conv.last_inbound_at = timezone.now() - timedelta(hours=25)
            self.conv.save(update_fields=['last_inbound_at'])
            late = self.file_post(url, {'file': SimpleUploadedFile('late.pdf', b'%PDF', content_type='application/pdf')})
            self.assertEqual((late.status_code, late.json()['code']), (409, 'window_closed'))
            self.assertEqual(ChatMedia.objects.count(), 0)

        self.conv.last_inbound_at = timezone.now()
        self.conv.status = ConversationStatus.CLOSED
        self.conv.save(update_fields=['last_inbound_at', 'status'])
        closed = self.file_post(url, {'file': SimpleUploadedFile('x.pdf', b'%PDF', content_type='application/pdf')})
        self.assertEqual(closed.status_code, 409)

    def test_flow_builder_test_chat_stores_the_file_without_calling_whatsapp(self):
        tester = Client.objects.create(wa_id='test-builder', full_name='Test client')
        conv = Conversation.objects.create(client=tester, status=ConversationStatus.QUEUED)
        with mock.patch('chatmedia.outbound.upload') as upload, mock.patch('chatbot.whatsapp.send') as send:
            res = self.file_post(f'/api/chat-media/admin/conversations/{conv.id}/send/',
                                 {'file': SimpleUploadedFile('note.pdf', b'%PDF-1.4', content_type='application/pdf')})
        self.assertEqual(res.status_code, 201, res.content)
        upload.assert_not_called()
        send.assert_not_called()
        msg = Message.objects.get(id=res.json()['message']['id'])
        self.assertEqual((msg.status, msg.type), ('sent', 'document'))


class AdvocateMediaTests(MediaFixture, TestCase):
    def test_advocate_sends_and_reads_files_only_in_her_own_matter(self):
        data = b'%PDF-1.4 deed'
        with (mock.patch('chatmedia.outbound.upload', return_value='META-2'),
              mock.patch('chatbot.whatsapp.send', return_value='wamid.ADV1')):
            res = self.file_post(f'/api/chat-media/advocate/matters/{self.case.id}/send/',
                                 {'file': SimpleUploadedFile('deed.pdf', data, content_type='application/pdf'),
                                  'caption': 'The deed'}, email='neema@pnj.co.tz')
        self.assertEqual(res.status_code, 201, res.content)
        last = res.json()['chat']['messages'][-1]
        self.assertEqual((last['type'], last['body'], last['mine']), ('document', 'The deed', True))
        self.assertEqual(res.json()['media']['kind'], 'document')
        self.assertEqual(list(res.json()['attachments']), [last['id']])

        self.conv.refresh_from_db()
        self.assertEqual(self.conv.taken_over_by_id, self.neema.id)
        self.assertEqual(self.call('get', f'/api/chat-media/advocate/matters/{self.case.id}/', email='neema@pnj.co.tz').status_code, 200)
        self.assertEqual(self.call('get', f'/api/chat-media/advocate/matters/{self.case.id}/', email='baraka@pnj.co.tz').status_code, 404)
        self.assertEqual(self.call('get', f'/api/chat-media/advocate/matters/{self.case.id}/', email='juma@pnj.co.tz').status_code, 403)
        self.assertEqual(self.client.get(f'/api/chat-media/advocate/matters/{self.case.id}/').status_code, 401)

    def test_advocate_must_have_started_work_and_window_must_be_open(self):
        self.case.status = 'advocate_assigned'
        self.case.save(update_fields=['status'])
        url = f'/api/chat-media/advocate/matters/{self.case.id}/send/'
        res = self.file_post(url, {'file': SimpleUploadedFile('x.pdf', b'%PDF', content_type='application/pdf')}, email='neema@pnj.co.tz')
        self.assertEqual(res.status_code, 409)

        self.case.status = 'active'
        self.case.save(update_fields=['status'])
        self.conv.last_inbound_at = timezone.now() - timedelta(hours=25)
        self.conv.save(update_fields=['last_inbound_at'])
        res = self.file_post(url, {'file': SimpleUploadedFile('x.pdf', b'%PDF', content_type='application/pdf')}, email='neema@pnj.co.tz')
        self.assertEqual((res.status_code, res.json()['code']), (409, 'window_closed'))


class TeamMediaTests(MediaFixture, TestCase):
    def test_a_file_on_its_own_is_a_team_message_and_both_sides_can_open_it(self):
        data = b'%PDF-1.4 court order'
        with mock.patch('cases.team_chat._notify') as notify:
            res = self.file_post('/api/chat-media/team/send/',
                                 {'file': SimpleUploadedFile('order.pdf', data, content_type='application/pdf')},
                                 email='neema@pnj.co.tz')
        self.assertEqual(res.status_code, 201, res.content)
        notify.assert_called_once()
        message = TeamMessage.objects.get()
        self.assertEqual((message.body, message.author_id), ('', self.neema.id))
        row = res.json()['media']
        self.assertEqual(row['kind'], 'document')
        self.assertEqual(res.json()['attachments'][str(message.id)][0]['file_name'], 'order.pdf')
        opened, body = self.sent(row['url'])
        self.assertEqual((opened.status_code, body), (200, data))

        mine = self.call('get', '/api/chat-media/team/', email='neema@pnj.co.tz').json()
        self.assertEqual(list(mine['attachments']), [str(message.id)])
        theirs = self.call('get', '/api/chat-media/team/', email='baraka@pnj.co.tz').json()
        self.assertEqual(theirs['attachments'], {})
        clc = self.call('get', f'/api/chat-media/team/{self.neema.id}/').json()
        self.assertEqual(list(clc['attachments']), [str(message.id)])

    def test_clc_sends_a_team_file_and_empty_messages_are_still_refused(self):
        res = self.file_post(f'/api/chat-media/team/{self.neema.id}/send/',
                             {'file': SimpleUploadedFile('plot.png', b'\x89PNG', content_type='image/png'),
                              'body': 'Look at this'})
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual((res.json()['media']['kind'], res.json()['messages'][-1]['from_clc']), ('image', True))

        empty = self.file_post(f'/api/chat-media/team/{self.neema.id}/send/', {'body': '   '})
        self.assertEqual((empty.status_code, empty.json()['detail']), (400, 'Write a message first.'))
        not_json = self.file_post(f'/api/chat-media/team/{self.neema.id}/send/', {'body': 'x' * 4001})
        self.assertEqual(not_json.status_code, 400)  # posted as a normal form, still refused
        self.assertEqual(self.call('get', f'/api/chat-media/team/{self.neema.id}/', email='juma@pnj.co.tz').status_code, 403)
        self.assertEqual(self.client.get(f'/api/chat-media/team/{self.neema.id}/').status_code, 401)


class InboundMediaTests(MediaFixture, TestCase):
    def test_picture_sent_by_a_client_is_recorded_and_fetched_when_opened(self):
        msg = Message.objects.create(
            conversation=self.conv, direction='inbound', sender_type='client', type='image', body='My plot',
            payload={'type': 'image', 'image': {'id': 'META-IMG', 'mime_type': 'image/jpeg', 'caption': 'My plot',
                                                'sha256': 'a' * 64}}, status='received')
        media = ChatMedia.objects.get(message=msg)
        self.assertEqual((media.kind, media.mime_type, media.storage_key, media.size_bytes),
                         ('image', 'image/jpeg', '', 0))
        row = media_json(media)

        key = default_storage.save('whatsapp/test/photo.jpg', ContentFile(b'JPEGDATA'))
        with mock.patch('chatbot.whatsapp.download_media', return_value={
                'storage_key': key, 'sha256': 'b' * 64, 'size_bytes': 8, 'mime_type': 'image/jpeg',
                'file_name': 'photo.jpg'}) as download:
            opened, body = self.sent(row['url'])
        self.assertEqual((opened.status_code, body), (200, b'JPEGDATA'))
        download.assert_called_once_with('META-IMG', media.file_name)
        media.refresh_from_db()
        self.assertEqual((media.storage_key, media.size_bytes), (key, 8))

    def test_voice_note_and_video_are_recorded(self):
        audio = Message.objects.create(
            conversation=self.conv, direction='inbound', sender_type='client', type='audio', body=None,
            payload={'type': 'audio', 'audio': {'id': 'META-AUD', 'mime_type': 'audio/ogg; codecs=opus', 'voice': True}},
            status='received')
        a = ChatMedia.objects.get(message=audio)
        self.assertEqual((a.kind, a.mime_type, a.is_voice), ('audio', 'audio/ogg', True))
        self.assertTrue(a.file_name.endswith('.ogg'))

        video = Message.objects.create(
            conversation=self.conv, direction='inbound', sender_type='client', type='video', body=None,
            payload={'type': 'video', 'video': {'id': 'META-VID', 'mime_type': 'video/mp4'}}, status='received')
        v = ChatMedia.objects.get(message=video)
        self.assertEqual((v.kind, v.mime_type), ('video', 'video/mp4'))

    def test_a_case_document_reuses_the_file_the_existing_webhook_saved(self):
        msg = Message.objects.create(
            conversation=self.conv, direction='inbound', sender_type='client', type='document', body='The deed',
            payload={'type': 'document', 'document': {'id': 'META-DOC', 'mime_type': 'application/pdf',
                                                      'filename': 'deed.pdf', 'caption': 'The deed'}},
            status='received')
        placeholder = ChatMedia.objects.get(message=msg)
        self.assertEqual(placeholder.storage_key, '')

        key = default_storage.save('whatsapp/test/deed.pdf', ContentFile(b'%PDF-1.4'))
        Document.objects.create(case=self.case, message=msg, file_name='deed.pdf', mime_type='application/pdf',
                                size_bytes=8, storage_key=key, sha256='c' * 64)
        media = ChatMedia.objects.get(message=msg)
        self.assertEqual((media.kind, media.storage_key, media.size_bytes), ('document', key, 8))
        opened, body = self.sent(media_json(media)['url'])
        self.assertEqual((opened.status_code, body), (200, b'%PDF-1.4'))


class BackfillTests(MediaFixture, TestCase):
    def test_old_inbound_files_are_recorded_once(self):
        msg = Message.objects.create(
            conversation=self.conv, direction='inbound', sender_type='client', type='image', body='Old photo',
            payload={'type': 'image', 'image': {'id': 'OLD-IMG', 'mime_type': 'image/jpeg'}}, status='received')
        ChatMedia.objects.all().delete()  # what the database looks like before the app was installed
        call_command('backfill_chat_media')
        media = ChatMedia.objects.get(message=msg)
        self.assertEqual((media.kind, media.meta_media_id, media.caption), ('image', 'OLD-IMG', 'Old photo'))
        call_command('backfill_chat_media')
        self.assertEqual(ChatMedia.objects.filter(message=msg).count(), 1)

