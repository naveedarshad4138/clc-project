from django.urls import path

from . import api

urlpatterns = [
    path('', api.notifications),
    path('read/', api.mark_read),
]
