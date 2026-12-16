from django.apps import AppConfig


class ChatMediaConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'chatmedia'
    verbose_name = 'Chat media'

    def ready(self):
        # Recording files that clients send is additive: it listens to the existing webhook code
        # instead of changing it, and never blocks the webhook when a file cannot be fetched.
        from . import signals  # noqa: F401
