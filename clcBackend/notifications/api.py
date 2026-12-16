"""The bell in the portal: the in-app notifications of the role the person is working as."""
import uuid

from django.utils import timezone
from rest_framework.response import Response

from accounts.permissions import portal_api

from .models import Notification, NotifyChannel, NotifyStatus


def _mine(request):
    return Notification.objects.filter(membership_id=request.auth.get('membership_id'), channel=NotifyChannel.IN_APP)


@portal_api(['GET'])
def notifications(request):
    qs = _mine(request)
    return Response({
        'unread': qs.filter(read_at__isnull=True).count(),
        'items': [{'id': str(n.id), 'subject': n.subject or '', 'body': n.body or '', 'at': n.created_at, 'read': n.read_at is not None,
                   'entity_type': n.entity_type, 'entity_id': str(n.entity_id) if n.entity_id else None}
                  for n in qs.order_by('-created_at')[:20]],
    })


@portal_api(['POST'])
def mark_read(request):
    """Mark one notification (send its id) or, without an id, all of them as read."""
    qs = _mine(request).filter(read_at__isnull=True)
    if request.data.get('id'):
        try:
            qs = qs.filter(id=uuid.UUID(str(request.data['id'])))
        except ValueError:
            return Response({'detail': 'Unknown notification.'}, status=400)
    qs.update(read_at=timezone.now(), status=NotifyStatus.READ)
    return Response(status=204)
