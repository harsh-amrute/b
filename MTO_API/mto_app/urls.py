from django.urls import path

from procurement.views import ProcurementPlanningView
from .views import UIReportConfigurationsView, CCRMasterView,PlantMasterView

urlpatterns = [
    path('getUIReportConfiguration/', UIReportConfigurationsView.as_view(), name='Get UIReport Configuration'),
    path('getCCRMasterData/', CCRMasterView.as_view(), name='Get CCR Master Data'),
    path('getPlantMasterData/', PlantMasterView.as_view(), name='Get Plant Master Data'),
    path('getProcPlanningData/', ProcurementPlanningView.as_view(), name='Get Procurement Planning Data'),
]
