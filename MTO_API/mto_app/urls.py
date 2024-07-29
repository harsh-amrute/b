from django.urls import path
from production.views import EnquiryResponseView, FullKitOnSimulationView, GetOrderReschedulingDataView,BMTrendDataView, StockAllocationOnSimulationView, UpdateOrderDueDateView,GetOrdersForDDQView,AssignBufferView,AssignRouteView,AssignDueDateView, OrdersAtRiskView,GetBOMLevelWiseAllocationDataView,DDQBRCEAssignment
from poogi.views import GetDelayedOrdersForPoogiReasonAssignmentView,GetBMReportRemarksView,PoogiMajorMinorReasonMasterView,GetPoogiReasonsForDelayedOrdersAnalyticsDataView,AssignPoogiReasonForOrdersView
from procurement.views import BatchwiseComponentAllocationUpdateAtSimulationView, GetMaterialRequirementDayWiseDataView, GetOpenSODetailsView, GetOpenSOSummaryDataView, GetProdDataAfterSimulationView, GetProdDataForRMPMCoverageView, ProcurementPlanningView, GetMaterialRequirementDataView,GetRMPMBufferTrendMTOMTAView , ExpiditingRMAndSupplierView, ProcurementSimulationView
from .views import BufferMasterView, DeptMasterView, POOGIMajorMinorReasonView, PlantHolidayListView, RunDateTimeView, UIReportConfigurationsView, CCRMasterView,PlantMasterView, UpdateUserwiseUIReportConfigurationView, UserwiseUIReportConfigurationView,CCRGroupMasterView,MarketOperatingLeadTimeMasterView, CCRItemTypeMapView, DailyWorkingCalendarView, FOLDataView, RouteDetailsView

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
    path('getRMPMCoverageData/', GetProdDataForRMPMCoverageView.as_view(), name='RM PM wise coverage'),
    path('getUserwiseUIReportConfigurationData/', UserwiseUIReportConfigurationView.as_view(), name='Get user wise ui report config data from UserwiseUiReportConfiguration'),
    path('getRMPMBufferTrendData/',GetRMPMBufferTrendMTOMTAView.as_view(),name = ' Get RM PM buffer trend Data'),
    path('getExpiditingRMData/',ExpiditingRMAndSupplierView.as_view(),name = ' Get expiditing Rm supplier graph data'),
    path('UpdateUserwiseUIReportConfigurationData/', UpdateUserwiseUIReportConfigurationView.as_view(), name='Get user wise ui report config data from UserwiseUiReportConfiguration'),
    path('GetOrderReschedulingData/',GetOrderReschedulingDataView.as_view(),name = 'Get Order Rescheduling Data'),
    path('getBMTrendData/',BMTrendDataView.as_view(),name = 'Get BM trend data '),
    path('UpdateOrderDueDate/' ,UpdateOrderDueDateView.as_view(),name = 'Update Order Due Date'),
    path('getOrdersForDDQ/' ,GetOrdersForDDQView.as_view(),name = ' Get orders for Due Date Quatation'),
    path('updateBufferAssignment/',AssignBufferView.as_view(),name='Update buffer for the orders'),
    path('updateOrderDataRoute/',AssignRouteView.as_view(),name='Update routes for the orders'),
    path('updateOrderDueDate/',AssignDueDateView.as_view(),name='Update due date for the orders'),
    path('getCCRGroupMasterData/',CCRGroupMasterView.as_view(),name=' Get CCR Group Master Data'),
    path('getOrdersAtRiskData/',OrdersAtRiskView.as_view(),name='Get top 10 reasons for order at risk'),
    path('getMarketOperatingLeadTimeMasterData/',MarketOperatingLeadTimeMasterView.as_view(),name='Get market operating lead time data'),
    path('getCCRItemTypeMapping/',CCRItemTypeMapView.as_view(),name='Get CCR-ItemType Mapping'),
    path('getDailyWorkingCalendar/',DailyWorkingCalendarView.as_view(),name='Get Daily Working Calendar'),
    path('getFOLData/',FOLDataView.as_view(),name='Get FOL Data'),
    path('UpdateOrSimulateStockAllocation/',StockAllocationOnSimulationView.as_view(),name='Update or simulate stock allocation data'),
    path('UpdateFullkitOnSimulation/',FullKitOnSimulationView.as_view(),name='Update fullkit data on simulation'),
    path('getRouteDetails/',RouteDetailsView.as_view(),name='Get Route Details'),
    path('getPoogiReasonForDealyedOrdersData/',GetDelayedOrdersForPoogiReasonAssignmentView.as_view(),name='Poogi reasons for delayed orders'),
    path('getBMReportRemarksData/',GetBMReportRemarksView.as_view(),name='Get remarks for the order'),
    path('getPoogiReasonMasterData/',PoogiMajorMinorReasonMasterView.as_view(),name='Get poogi reason master view'),
    path('getPoogiReasonForDelayedOrdersAnalyticsData/',GetPoogiReasonsForDelayedOrdersAnalyticsDataView.as_view(),name='get the analytics data for delayed orders'),
    path('updatePoogiReasonsforOrders/',AssignPoogiReasonForOrdersView.as_view(),name='Assignment of the poogi reasons for the order'),
    path('getBOMLevelWiseAllocationData/',GetBOMLevelWiseAllocationDataView.as_view(),name='get the level wise allocation data'),
    path('BRCEAssignment/',DDQBRCEAssignment.as_view(),name='assign buffer route FOL and release date in a single api'),
    path('UpdateProcurementSimulationData/',ProcurementSimulationView.as_view(),name='Insert procurement simulation data')
    
]