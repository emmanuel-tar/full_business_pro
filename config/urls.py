from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from apps.core_views import home, dashboard
urlpatterns = [
 path('', home, name='home'), path('dashboard/', dashboard, name='dashboard'),
 path('accounts/', include('apps.accounts.urls')), path('rooms/', include('apps.rooms.urls')),
 path('bookings/', include('apps.bookings.urls')), path('frontdesk/', include('apps.frontdesk.urls')), path('finance/', include('apps.finance.urls')),
 path('admin/', admin.site.urls),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
