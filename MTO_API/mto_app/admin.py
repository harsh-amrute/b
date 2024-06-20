from django.contrib import admin

# Register your models here.

# admin.py
from import_export import resources, fields
from import_export.widgets import BooleanWidget
from import_export.admin import ImportExportModelAdmin
from .models import BufferMaster, CCRGroupMaster, CCRMaster, POOGIMajorReason, POOGIMinorReason, PlantHolidayList, PlantMaster, ProjectionOrder, UIReportConfigurations, ProjectionOrderDetails, BOMHeader, BOMDetail, PendingOrder, BatchwiseOrderAllocation, MTOOrderData

class UIReportConfigurationsResource(resources.ModelResource):
    Visible = fields.Field(attribute='Visible', column_name='Visible', widget=BooleanWidget())

    class Meta:
        model = UIReportConfigurations
        skip_unchanged = True
        report_skipped = False
        import_id_fields = ['ReportName', 'Col_Code', 'Col_Position', 'Header']
        fields = ('ReportName', 'Col_Code', 'Col_Position', 'Header', 'Visible', 'CellAlignment', 'Value', 'TagID')

class UIReportConfigurationsAdmin(ImportExportModelAdmin):
    resource_class = UIReportConfigurationsResource

admin.site.register(UIReportConfigurations, UIReportConfigurationsAdmin)
admin.site.register(ProjectionOrderDetails)
admin.site.register(BOMDetail)
admin.site.register(BOMHeader)
admin.site.register(PendingOrder)
admin.site.register(BatchwiseOrderAllocation)
admin.site.register(MTOOrderData)
admin.site.register(ProjectionOrder)
admin.site.register(PlantMaster)
admin.site.register(CCRGroupMaster)
admin.site.register(CCRMaster)
admin.site.register(BufferMaster)
admin.site.register(PlantHolidayList)
admin.site.register(POOGIMajorReason)
admin.site.register(POOGIMinorReason)
