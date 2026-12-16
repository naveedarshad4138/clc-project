"""Private chat between CLC and each advocate: one thread per advocate, never a group.
Only that advocate and CLC Admins can read it; other advocates, firms and clients never can."""
import logging
import uuid

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.db.models import Count, F, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.response import Response

from accounts.models import MemberRole, Membership, MembershipStatus, OrgStatus
from accounts.permissions import admin_api, advocate_api
from notifications.models import Notification, NotifyChannel, NotifyStatus

from .consumers import CLC_GROUP, advocate_group
from .models import CaseAssignment, TeamMessage

log = logging.getLogger('cases')
MAX_LEN = 4000


def _notify(advocate):
    """Tell both sides' open pages to reload this thread. The chat must keep working if the live push does not."""
    try:
        for group in (CLC_GROUP, advocate_group(advocate.id)):
            async_to_sync(get_channel_layer().group_send)(group, {'type': 'changed', 'advocate': str(advocate.id)})
    except Exception:
        log.exception('team chat live push failed')


def _bell(advocate, author, body):
    """One bell entry per thread and person until they open it: a new message refreshes it instead of piling up."""
    if author.id == advocate.id:
        to, subject = Membership.objects.filter(role=MemberRole.CLC_ADMIN, status=MembershipStatus.ACTIVE), f'New message from {advocate.user.full_name}'
    else:
        to, subject = [advocate], 'New message from CLC'
    for m in to:
        n = Notification.objects.filter(membership=m, channel=NotifyChannel.IN_APP, entity_type='team_chat', entity_id=advocate.id, read_at__isnull=True).first()
        if n:
            n.subject, n.body, n.created_at = subject, body[:120], timezone.now()
            n.save(update_fields=['subject', 'body', 'created_at'])
        else:
            Notification.objects.create(membership=m, channel=NotifyChannel.IN_APP, subject=subject, body=body[:120], entity_type='team_chat', entity_id=advocate.id)


def _me(request):
    return Membership.objects.select_related('user', 'organization').get(id=request.auth.get('membership_id'))


def _json(m):
    return {'id': str(m.id), 'body': m.body, 'at': m.created_at, 'from_clc': m.author_id != m.advocate_id, 'author': m.author.user.full_name,
            'case_id': str(m.case_id) if m.case_id else None, 'case_ref': m.case.reference if m.case_id else None, 'seen': m.read_at is not None}


def _thread(advocate, viewer_is_clc):
    """The whole thread. Opening it marks what the other side wrote as read."""
    bells = Notification.objects.filter(channel=NotifyChannel.IN_APP, entity_type='team_chat', entity_id=advocate.id, read_at__isnull=True)
    (bells.filter(membership__role=MemberRole.CLC_ADMIN) if viewer_is_clc else bells.filter(membership=advocate)).update(read_at=timezone.now(), status=NotifyStatus.READ)
    mine = TeamMessage.objects.filter(advocate=advocate, read_at__isnull=True)
    if (mine.filter(author=advocate) if viewer_is_clc else mine.exclude(author=advocate)).update(read_at=timezone.now()):
        _notify(advocate)  # the writer's "Seen" appears at once
    msgs = TeamMessage.objects.filter(advocate=advocate).select_related('author__user', 'case').order_by('created_at')
    matters = CaseAssignment.objects.filter(advocate=advocate, ended_at__isnull=True).select_related('case').order_by('-case__updated_at')
    return {'advocate': {'id': str(advocate.id), 'name': advocate.user.full_name, 'firm': advocate.organization.name},
            'messages': [_json(m) for m in msgs],
            'matters': [{'id': str(a.case_id), 'reference': a.case.reference} for a in matters]}


def _send(request, advocate, author):
    body = (request.data.get('body') or '').strip()
    if not body:
        return Response({'detail': 'Write a message first.'}, status=400)
    if len(body) > MAX_LEN:
        return Response({'detail': f'A message can be at most {MAX_LEN} characters.'}, status=400)
    case = None
    if request.data.get('case_id'):
        try:
            case_id = uuid.UUID(str(request.data['case_id']))
        except ValueError:
            return Response({'detail': 'Choose a matter from the list.'}, status=400)
        a = CaseAssignment.objects.filter(advocate=advocate, ended_at__isnull=True, case_id=case_id).select_related('case').first()
        if a is None:
            return Response({'detail': 'That matter is not assigned to this advocate.'}, status=400)
        case = a.case
    TeamMessage.objects.create(advocate=advocate, author=author, case=case, body=body)
    _bell(advocate, author, body)
    _notify(advocate)
    return Response(_thread(advocate, viewer_is_clc=author.id != advocate.id), status=201)


# ---------------------------------------------------------------- CLC Admin side

@admin_api(['GET'])
def threads(request):
    """Every advocate CLC can chat with, newest conversation first, with how many of their messages are unread."""
    last = {m.advocate_id: m for m in TeamMessage.objects.order_by('advocate_id', '-created_at').distinct('advocate_id')}
    unread = dict(TeamMessage.objects.filter(read_at__isnull=True, author_id=F('advocate_id')).values_list('advocate_id').annotate(n=Count('id')))
    members = (Membership.objects.filter(role=MemberRole.ADVOCATE)
               .filter(Q(status=MembershipStatus.ACTIVE, user__is_active=True, organization__status=OrgStatus.APPROVED) | Q(id__in=list(last)))
               .select_related('user', 'organization'))
    rows = [{'id': str(m.id), 'name': m.user.full_name, 'firm': m.organization.name, 'unread': unread.get(m.id, 0),
             'last_message': (last[m.id].body[:90] if m.id in last else ''), 'last_at': last[m.id].created_at if m.id in last else None}
            for m in members]
    rows.sort(key=lambda r: r['name'].lower())
    rows.sort(key=lambda r: r['last_at'].timestamp() if r['last_at'] else 0, reverse=True)
    return Response(rows)


@admin_api(['GET'])
def unread(request):
    """How many advocate messages nobody at CLC has opened yet (the sidebar badge)."""
    return Response({'unread': TeamMessage.objects.filter(read_at__isnull=True, author_id=F('advocate_id')).count()})


@admin_api(['GET', 'POST'])
def thread(request, advocate_id):
    advocate = get_object_or_404(Membership.objects.select_related('user', 'organization'), id=advocate_id, role=MemberRole.ADVOCATE)
    if request.method == 'POST':
        if advocate.status != MembershipStatus.ACTIVE:
            return Response({'detail': 'This advocate is no longer active.'}, status=409)
        return _send(request, advocate, _me(request))
    return Response(_thread(advocate, viewer_is_clc=True))


# ---------------------------------------------------------------- advocate side

@advocate_api(['GET', 'POST'])
def my_thread(request):
    """The advocate's own thread with CLC: the only one they can ever reach."""
    me = _me(request)
    if request.method == 'POST':
        return _send(request, me, me)
    return Response(_thread(me, viewer_is_clc=False))


@advocate_api(['GET'])
def my_unread(request):
    me = _me(request)
    return Response({'unread': TeamMessage.objects.filter(advocate=me, read_at__isnull=True).exclude(author=me).count()})
