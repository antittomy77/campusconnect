from django.contrib import admin
from django.urls import include, path

from apps.dashboard.views import home_view

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', home_view, name='root_home'),
    path('accounts/', include('apps.accounts.urls')),
    path('academics/', include('apps.academics.urls')),
    path('attendance/', include('apps.attendance.urls')),
    path('results/', include('apps.results.urls')),
    path('dashboard/', include('apps.dashboard.urls')),
]
