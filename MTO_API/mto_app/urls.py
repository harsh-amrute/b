from django.urls import path
from production.views import EnquiryResponseView, GetOrderReshedulingDataView

from procurement.views import BatchwiseComponentAllocationUpdateAtSimulationView, GetMaterialRequirementDayWiseDataView, GetOpenSODetailsView, GetOpenSOSummaryDataView, GetProdDataAfterSimulationView, GetProdDataForRmPmCoverageView, ProcurementPlanningView, GetMaterialRequirementDataView,GetRmPmBufferTrendMTOView , ExpiditingRmView
from .views import BufferMasterView, DeptMasterView, POOGIMajorMinorReasonView, PlantHolidayListView, RunDateTimeView, UIReportConfigurationsView, CCRMasterView,PlantMasterView, UserwiseUIReportConfigurationView

urlpatterns = [
    path('getUIReportConfiguration/', UIReportConfigurationsView.as_view(), name='Get UIReport Configuration'),
    path('getCCRMasterData/', CCRMasterView.as_view(), name='Get CCR Master Data'),
    path('getPlantMasterData/', PlantMasterView.as_view(), name='Get Plant Master Data'),
    path('getProcPlanningData/', ProcurementPlanningView.as_view(), name='Get Procurement Planning Data'),
    path('getBufferMasterData/', BufferMasterView.as_view(), name='Get Buffer Master Data'),
    path('getPlantHolidayListData/', PlantHolidayListView.as_view(), name='Get PlantHolidayList Data'),
    path('updateBatchwiseCompAllocAtSimulation/', BatchwiseComponentAllocationUpdateAtSimulationView.as_view(), name='Update simulated quantity in Batchwise Component Allocation'),
    path('getProdDataAfterSimulation/', GetProdDataAfterSimulationView.as_view(), name='Get Prod Data After Simulation'),
    path('getOpenSOSummaryData/', GetOpenSOSummaryDataView.as_view(), name='Get Open SO Summary Data'),
    path('getOpenSODetailsData/', GetOpenSODetailsView.as_view(), name='Get Open SO Details Data'),
    path('getMaterialRequirementData/', GetMaterialRequirementDataView.as_view(), name='Get Material Requirement Data'),
    path('getPOOGIMajorMinorReason/', POOGIMajorMinorReasonView.as_view(), name='Get POOGI Major Reason'),
    path('getDeptMasterData/', DeptMasterView.as_view(), name='Get Department Master Data'),
    path('getMaterialRequirementDayWiseData/', GetMaterialRequirementDayWiseDataView.as_view(), name='Get Material Requirement day wise Data'),
    path('getRunDate/', RunDateTimeView.as_view(), name='Get run date from RunDateTime'),
    path('getEnquiryResponseData/', EnquiryResponseView.as_view(), name='Get Enquiry Response Data'),
    path('getRmPmCoverageData/', GetProdDataForRmPmCoverageView.as_view(), name='RM PM wise coverage'),
    path('getUserwiseUIReportConfigurationData/', UserwiseUIReportConfigurationView.as_view(), name='Get user wise ui report config data from UserwiseUiReportConfiguration'),
    path('getRmPmBufferTrendData/',GetRmPmBufferTrendMTOView.as_view(),name = ' Get RM PM buffer trend Data'),
    path('getExpiditingRmData/',ExpiditingRmView.as_view(),name = ' Get expiditing Rm supplier graph data')
]