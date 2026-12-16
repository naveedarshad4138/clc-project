from django.urls import path

from . import api

urlpatterns = [
    # CLC inbox
    path('admin/conversations/<uuid:conversation_id>/', api.admin_conversation_media),
    path('admin/conversations/<uuid:conversation_id>/send/', api.admin_conversation_send),
    # Advocate matter chat
    path('advocate/matters/<uuid:case_id>/', api.advocate_matter_media),
    path('advocate/matters/<uuid:case_id>/send/', api.advocate_matter_send),
    # Private CLC <-> advocate team chat
    path('team/', api.advocate_team_media),
    path('team/send/', api.advocate_team_send),
    path('team/<uuid:advocate_id>/', api.admin_team_media),
    path('team/<uuid:advocate_id>/send/', api.admin_team_send),
    # Signed file links used by <img>, <audio> and <video>
    path('files/<uuid:media_id>/', api.file),
]
