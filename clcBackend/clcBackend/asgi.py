"""
ASGI config for clcBackend project.

HTTP goes to Django as before; WebSocket goes to the live team chat.

For more information on this file, see
https://docs.djangoproject.com/en/6.1/howto/deployment/asgi/
"""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'clcBackend.settings')

django_asgi = get_asgi_application()  # loads the apps; the imports below need that first

from channels.routing import ProtocolTypeRouter, URLRouter  # noqa: E402
from channels.security.websocket import AllowedHostsOriginValidator  # noqa: E402
from django.urls import path  # noqa: E402

from cases.consumers import TeamChatConsumer  # noqa: E402

application = ProtocolTypeRouter({
    'http': django_asgi,
    'websocket': AllowedHostsOriginValidator(URLRouter([path('ws/team-chat/', TeamChatConsumer.as_asgi())])),
})
