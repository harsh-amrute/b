from django.urls import path

from procurement.views import ProcurementPlanningView
from .views import BufferMasterView, PlantHolidayListView, UIReportConfigurationsView, CCRMasterView,PlantMasterView

urlpatterns = [
    path('getUIReportConfiguration/', UIReportConfigurationsView.as_view(), name='Get UIReport Configuration'),
    path('getCCRMasterData/', CCRMasterView.as_view(), name='Get CCR Master Data'),
    path('getPlantMasterData/', PlantMasterView.as_view(), name='Get Plant Master Data'),
    path('getProcPlanningData/', ProcurementPlanningView.as_view(), name='Get Procurement Planning Data'),
    path('getBufferMasterData/', BufferMasterView.as_view(), name='Get Buffer Master Data'),
    path('getPlantHolidayListData/', PlantHolidayListView.as_view(), name='Get PlantHolidayList Data'),
]
