"""Live push for the team chat. The socket only says "something changed"; the page then reloads over the
normal authenticated API, so no message text ever travels on the socket."""
from urllib.parse import parse_qs

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import TokenError

from accounts.models import MemberRole
from tracking.models import UserSession

CLC_GROUP = 'teamchat-clc'  # every CLC Admin working right now


def advocate_group(membership_id):
    return f'teamchat-adv-{membership_id}'


@database_sync_to_async
def _group_for(token):
    """Same rules as the REST guards: a portal token for CLC Admin or advocate whose session is still open."""
    auth = JWTAuthentication()
    try:
        claims = auth.get_validated_token(token)
        auth.get_user(claims)
    except (AuthenticationFailed, TokenError):
        return None
    if claims.get('scope') != 'portal' or claims.get('role') not in (MemberRole.CLC_ADMIN, MemberRole.ADVOCATE):
        return None
    if not UserSession.objects.filter(id=claims.get('session_id'), membership_id=claims.get('membership_id'), ended_at__isnull=True).exists():
        return None
    return CLC_GROUP if claims['role'] == MemberRole.CLC_ADMIN else advocate_group(claims['membership_id'])


class TeamChatConsumer(AsyncJsonWebsocketConsumer):
    group = None

    async def connect(self):
        # A browser cannot set headers on a WebSocket, so the access token comes in the address.
        self.group = await _group_for(parse_qs(self.scope['query_string'].decode()).get('token', [''])[0])
        if not self.group:
            await self.close(code=4403)
            return
        await self.channel_layer.group_add(self.group, self.channel_name)
        await self.accept()

    async def disconnect(self, code):
        if self.group:
            await self.channel_layer.group_discard(self.group, self.channel_name)

    async def changed(self, event):  # sent by team_chat._notify
        await self.send_json({'type': 'changed', 'advocate': event['advocate']})
