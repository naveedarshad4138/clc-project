import uuid
from types import SimpleNamespace
from unittest import mock

from django.test import TestCase

from accounts.models import Membership, MembershipStatus, Organization, OrgStatus, OrgType, User

from .models import Notification
from .services import notify_client_message


class ClientMessageAlertTests(TestCase):
    """A client writing in rings the Admin bell and the bell of the advocate holding the matter."""

    def setUp(self):
        clc = Organization.objects.create(type=OrgType.CLC, name='Community Legal Clinic', status=OrgStatus.APPROVED)
        firm = Organization.objects.create(type=OrgType.LAW_FIRM, name='PNJ Legal', status=OrgStatus.APPROVED)
        self.admin_user = User.objects.create_user('admin@clc.tz', 'pw-12345', full_name='Amina Admin')
        self.admin = Membership.objects.create(user=self.admin_user, organization=clc, role='clc_admin',
                                               status=MembershipStatus.ACTIVE)
        self.advocate_user = User.objects.create_user('neema@pnj.co.tz', 'pw-12345', full_name='Neema Lyimo')
        self.advocate = Membership.objects.create(user=self.advocate_user, organization=firm, role='advocate',
                                                   status=MembershipStatus.ACTIVE)
        self.client_row = SimpleNamespace(full_name='Baraka Mushi', phone_e164='+255712000000')
        self.conversation = SimpleNamespace(id=uuid.uuid4(), case_id=uuid.uuid4())
        self.message = SimpleNamespace(body='Nahitaji msaada na mkataba', type='text')

    def test_admin_and_assigned_advocate_are_alerted_once_per_burst(self):
        assignment = SimpleNamespace(advocate=self.advocate)
        with mock.patch('notifications.services.current_assignment', return_value=assignment):
            notify_client_message(self.conversation, self.message, self.client_row)
            notify_client_message(self.conversation, self.message, self.client_row)

        admin_rows = Notification.objects.filter(membership=self.admin, channel='in_app')
        advocate_rows = Notification.objects.filter(membership=self.advocate, entity_type='case_message')
        self.assertEqual(admin_rows.count(), 1)
        self.assertEqual(advocate_rows.count(), 1)
        row = advocate_rows.get()
        self.assertEqual(row.body, 'Nahitaji msaada na mkataba')
        self.assertEqual(row.entity_id, self.conversation.case_id)

    def test_unassigned_chat_alerts_the_admins_only(self):
        with mock.patch('notifications.services.current_assignment', return_value=None):
            notify_client_message(self.conversation, self.message, self.client_row)
        self.assertTrue(Notification.objects.filter(membership=self.admin).exists())
        self.assertFalse(Notification.objects.filter(membership=self.advocate).exists())
