from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone

from .models import UserSession


class SessionActivityMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated:
            session_key = request.session.session_key
            if session_key:
                UserSession.objects.filter(
                    session_key=session_key,
                    terminated_at__isnull=True,
                ).update(last_seen=timezone.now())
            if (
                request.user.must_change_password
                and request.path not in (
                    reverse('password_change'),
                    reverse('password_change_done'),
                    reverse('logout'),
                )
            ):
                return redirect('password_change')
        return self.get_response(request)
