"""Alerts that are not tied to a single app (a client writing in, an appointment reminder)."""
from accounts.models import MemberRole, Membership, MembershipStatus, OrgType
from cases.models import CaseAssignment

from .models import Notification, NotifyChannel


def admin_memberships():
    """The active CLC Administrators who see the portal bells."""
    return Membership.objects.filter(role=MemberRole.CLC_ADMIN, status=MembershipStatus.ACTIVE,
                                     organization__type=OrgType.CLC)


def current_assignment(case_id):
    if not case_id:
        return None
    return (CaseAssignment.objects.filter(case_id=case_id, ended_at__isnull=True)
            .select_related('advocate__user').first())


def bell(membership, subject, body, entity_type, entity_id):
    """One unread bell per person per item: a burst of messages does not flood the list."""
    if Notification.objects.filter(membership=membership, channel=NotifyChannel.IN_APP,
                                   entity_type=entity_type, entity_id=entity_id,
                                   subject=subject, read_at__isnull=True).exists():
        return None
    return Notification.objects.create(membership=membership, channel=NotifyChannel.IN_APP,
                                       subject=subject, body=body, entity_type=entity_type,
                                       entity_id=entity_id)


def notify_client_message(conversation, message, client):
    """A client wrote in on a chat that is with staff, or on an assigned matter.

    CLC Administrators get the conversation alert; the advocate currently handling the matter gets
    the matter alert. Bot-only chats are left to the bot and do not ring anyone's bell.
    """
    name = client.full_name or client.phone_e164 or 'A client'
    preview = (message.body or '').strip()
    if not preview:
        preview = f'Sent a {message.type}.'
    preview = preview[:160]
    subject = f'New message from {name}'

    assignment = current_assignment(conversation.case_id)
    if assignment:
        bell(assignment.advocate, subject, preview, 'case_message', conversation.case_id)
    for membership in admin_memberships():
        bell(membership, subject, preview, 'conversation', conversation.id)
