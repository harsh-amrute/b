from django.urls import path
from .views import UIReportConfigurationsView

urlpatterns = [
    path('getUIReportConfiguration/', UIReportConfigurationsView.as_view(), name='Get UIReport Configuration'),
]
