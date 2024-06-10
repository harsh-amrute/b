from decimal import Decimal
from django.db import models

# Create your models here.


# ========================================================
# BOM Tables
# ======================================================== 

# ========================================================
# Projection_Order model
# ========================================================
class ProjectionOrder(models.Model):
    order_id = models.CharField(max_length=200, primary_key=True)
    cust_code = models.CharField(max_length=50, null=True, blank=True)
    cust_name = models.CharField(max_length=50, null=True, blank=True)
    customer_expected_date = models.DateField()
    order_date = models.CharField(max_length=50)
    plant_code = models.CharField(max_length=50)
 
    class Meta:
        db_table = "Projection_Order"
    def __str__(self):
        return f'BOM {self.order_id}'
        
# ========================================================
# Projection_OrderDetails model
# ========================================================
class ProjectionOrderDetails(models.Model):
    order_id = models.ForeignKey(ProjectionOrder, on_delete=models.CASCADE, related_name="projection_orders", related_query_name="projection_orders")
    line_item = models.CharField(max_length=200)
    item_code = models.CharField(max_length=50)
    quantity = models.DecimalField(max_digits=13, decimal_places=3)
    dispatch_quantity = models.DecimalField(max_digits=13, decimal_places=3, null=True, blank=True)
    balance_order_qty = models.DecimalField(max_digits=13, decimal_places=3)
    order_value = models.DecimalField(max_digits=13, decimal_places=3, null=True, blank=True)
    class Meta:
        db_table = "Projection_Order_Details"
        constraints = [
            models.UniqueConstraint(
                fields=["order_id", "line_item"], name="pk_projectionorderdata"
            )
        ]
    def __str__(self):
        return f"{self.order_id} - {self.line_item}"


# ========================================================
# PendingOrder model
# ========================================================
class PendingOrder(models.Model):
    item_code = models.CharField(max_length=50)
    plant_code = models.CharField(max_length=50)
    identifier = models.CharField(max_length=50, null=True, blank=True)       
    order_qty = models.DecimalField(max_digits=13, decimal_places=3)
    type = models.CharField(max_length=50) 
 
    class Meta:
        db_table = 'PendingOrder'
        constraints = [
            models.UniqueConstraint(fields=['item_code', 'plant_code', 'type'], name='pending_Order_pkey')
        ]
 
    def __str__(self):
        return f'{self.item_code} - {self.plant_code} - {self.type}'
    

# ========================================================
# BOM_HDR model
# ========================================================
class BOMHeader(models.Model):
    bom_srl_no = models.DecimalField(max_digits=13, decimal_places=0, primary_key=True)
    plant_code = models.CharField(max_length=50)
    parent_item_code = models.CharField(max_length=50)
    parent_uom = models.CharField(max_length=50, null=True, blank=True)
    parent_qty = models.DecimalField(max_digits=13, decimal_places=0)
    is_active = models.BooleanField()
    from_lot_no = models.CharField(max_length=50, null=True, blank=True)
    to_lot_no = models.CharField(max_length=50, null=True, blank=True)
    alternate_bom = models.BooleanField(null=True, blank=True)
    batch_size = models.CharField(max_length=50, null=True, blank=True)
 
    class Meta:
        db_table = 'BOM_HDR'
 
    def __str__(self):
        return f'BOM {self.bom_srl_no}'
    

# ========================================================
# BOM_DTL model
# ======================================================== 
class BOMDetail(models.Model):
    bom_srl_no = models.ForeignKey(BOMHeader, on_delete=models.CASCADE, related_name="bom_headers", related_query_name="bom_header")
    item_srl_no = models.DecimalField(max_digits=13, decimal_places=0)
    component_item_code = models.CharField(max_length=50)
    component_uom = models.CharField(max_length=50, null=True, blank=True)
    conversion = models.DecimalField(max_digits=13, decimal_places=3, null=True, blank=True)
    component_qty = models.DecimalField(max_digits=13, decimal_places=5)

 
    class Meta:
        db_table = 'BOM_DTL'
        constraints = [
            models.UniqueConstraint(fields=['bom_srl_no', 'item_srl_no'], name='PK_BOMSrlNO_ItemSrlNo')
        ]
 
    def __str__(self):
        return f'{self.bom_srl_no} - {self.item_srl_no}'
    
    
# ========================================================
# Batchwise_OrderAllocation model
# ======================================================== 
class BatchwiseOrderAllocation(models.Model):
    order_id = models.CharField(max_length=200)
    line_item = models.CharField(max_length=200)
    item_code = models.CharField(max_length=50)
    plant_code = models.CharField(max_length=50)
    order_qty = models.DecimalField(max_digits=13, decimal_places=0)
    stock_on_hand = models.IntegerField(null=True, blank=True)
    stock_in_qc = models.IntegerField(null=True, blank=True)
    stock_in_transit = models.IntegerField(null=True, blank=True)
    order_remaining = models.DecimalField(max_digits=13, decimal_places=0)
    identifier = models.CharField(max_length=50)
 
    class Meta:
        db_table = 'Batchwise_OrderAllocation'
        constraints = [
            models.UniqueConstraint(fields=['order_id', 'line_item'], name='orderallocation_batchwise_pkey')
        ]
 
    def __str__(self):
        return f'{self.order_id} - {self.line_item}'
            
# ========================================================
# SKU_Master model
# ======================================================== 
class SKUMaster(models.Model):
    item_code = models.CharField(max_length=50, primary_key=True) 
    item_description = models.CharField(max_length=100)
    attributes = models.JSONField(null=True, blank=True)

    class Meta:
        db_table = 'SKUMaster'

    def __str__(self):
        return f'{self.item_code}'

# ========================================================
# Calculate_BOMRequirement model
# ======================================================== 
class CalculateBOMRequirement(models.Model):
    srl_no = models.CharField(max_length=50)
    order_id = models.CharField(max_length=50)
    line_item = models.CharField(max_length=50)
    parent_item_code = models.CharField(max_length=50)
    plant_code = models.CharField(max_length=50)
    component_item_code = models.CharField(max_length=50)
    component_requirement = models.DecimalField(max_digits=18, decimal_places=3)
    bom_level = models.IntegerField()
    prev_srl_no = models.CharField(max_length=50)

    class Meta:
        db_table = 'Calculate_BOMRequirement'
        constraints = [
            models.UniqueConstraint(fields=['order_id', 'line_item', 'srl_no'], name='calculate_bom_requirement_key')
        ]

    def __str__(self):
        return f'{self.order_id} - {self.line_item} - {self.srl_no}'

# ========================================================
# Batchwise_ComponentAllocation model
# ======================================================== 
class BatchwiseComponentAllocation(models.Model):
    srl_no = models.CharField(max_length=50)
    order_id = models.CharField(max_length=200)
    line_item = models.CharField(max_length=200)
    item_code = models.CharField(max_length=50)
    plant_code = models.CharField(max_length=50)
    parent_code = models.CharField(max_length=50)
    bom_level = models.IntegerField()
    order_qty = models.DecimalField(max_digits=13, decimal_places=3)
    stock_on_hand = models.IntegerField(null=True, blank=True)
    stock_in_qc = models.IntegerField(null=True, blank=True)
    stock_in_transit = models.IntegerField(null=True, blank=True)
    order_remaining = models.DecimalField(max_digits=13, decimal_places=3)
    identifier = models.CharField(max_length=50, null=True, blank=True)
    simulated_qty = models.DecimalField(max_digits=13, decimal_places=3)

    class Meta:
        db_table = 'Batchwise_ComponentAllocation'
        constraints = [
            models.UniqueConstraint(fields=['srl_no', 'order_id', 'line_item'], name='componentallocation_batchwise_pkey')
        ]

    def __str__(self):
        return f'{self.srl_no} - {self.order_id} - {self.line_item}'

# ========================================================
# EcoStock model
# ========================================================
class EcoStock(models.Model):
    item_code = models.ForeignKey(SKUMaster, on_delete=models.CASCADE, related_name="sku_master", related_query_name="sku_master")
    plant_code = models.ForeignKey(PlantMaster, on_delete=models.CASCADE, related_name="master_plant", related_query_name="master_plant")
    identifier = models.CharField(max_length=50, null=True, blank=True)
    quantity = models.DecimalField(max_digits=13, decimal_places=3)
    type = models.CharField(max_length=50)
    allocated_so_items = models.CharField(max_length=50, null=True, blank=True)
 
    class Meta:
        db_table = 'EcoStock'
        constraints = [
            models.UniqueConstraint(
                fields=["item_code", "plant_code", "type"], name="PK_eco_stock"
            )
        ]
 
    def __str__(self):
        return f'- {self.item_code} - {self.plant_code} - {self.type}'
  

# ========================================================
# DBR Tables
# ======================================================== 

# ========================================================
# UI_ReportConfigurations model
# ========================================================
class UIReportConfigurations(models.Model):
    reportName = models.CharField(max_length=200)
    col_code = models.CharField(max_length=200)
    col_position = models.IntegerField()
    header = models.CharField(max_length=200)
    visible = models.BooleanField()
    cellAlignment = models.CharField(max_length=50, blank=True, null=True)
    value = models.CharField(max_length=50, blank=True, null=True)
    tagID = models.CharField(max_length=50, blank=True, null=True)
   
 
    class Meta:
        db_table = 'UI_ReportConfigurations'
 
    def __str__(self):
        return self.reportName


class MTOOrderData(models.Model):
    order_id = models.CharField(max_length=200, primary_key=True)
    prod_buff_id = models.IntegerField()    
    prod_buff_date = models.DateField(null=True, blank=True)
    proc_rope_id = models.IntegerField(null=True, blank=True)
    proc_rope_date = models.DateField(null=True, blank=True)
    due_date = models.DateField(null=True, blank=True)
    planned_release_date = models.DateField(null=True, blank=True)
    actual_released_date = models.DateField(null=True, blank=True)
    order_entry_date = models.DateField()
    pre_order_buffer_size = models.IntegerField(null=True, blank=True)
    post_order_buffer_size = models.IntegerField(null=True, blank=True)
    bpp = models.FloatField(null=True, blank=True)
    color = models.CharField(max_length=20, null=True, blank=True)
    delay_days = models.IntegerField(null=True, blank=True)
    is_rm_released = models.BinaryField(max_length=1, default=b'\x00')
    can_finish_from_ui = models.BinaryField(max_length=1, default=b'\x00')
    is_manual_buffer_assigned = models.BinaryField(max_length=1)
    expected_due_date = models.DateField(null=True, blank=True)
    cust_code = models.CharField(max_length=20, null=True, blank=True)
    order_clearance_flag = models.CharField(max_length=1)
    order_value = models.DecimalField(max_digits=13, decimal_places=2, null=True, blank=True)
    class Meta:
        db_table = 'MTO_OrderData'
 
    def __str__(self):
        return f'Order {self.order_id}'

# ========================================================
# MTO_LineItemData model
# ========================================================
class MTOLineItemData(models.Model):
    order_id = models.CharField(max_length=200)  
    line_id = models.CharField(max_length=200)
    item_code = models.CharField(max_length=200)
    item_desc = models.CharField(max_length=200, null=True, blank=True)
    plant_id = models.IntegerField() 
    dept_id = models.IntegerField()
    major_id = models.IntegerField(null=True, blank=True)
    minor_id = models.IntegerField(null=True, blank=True)
    total_qty = models.DecimalField(max_digits=13, decimal_places=3, null=True, blank=True)
    pending_qty = models.DecimalField(max_digits=13, decimal_places=3, null=True, blank=True)
    pending_ccr_qty = models.DecimalField(max_digits=13, decimal_places=3, null=True, blank=True)
    ccr_id = models.IntegerField()
    line_entry_date = models.DateField() # dont want nullable
    is_finished = models.BooleanField(default=b'\x00') # default value needs to be zero
    order_value = models.DecimalField(max_digits=13, decimal_places=2, null=True, blank=True)

    class Meta:
        db_table = 'MTO_LineItemData'
        constraints = [
            models.UniqueConstraint(fields=['order_id', 'line_id'], name='MTO_LineItemData_PK')
        ]
 
    def __str__(self):
        return f'{self.order_id}-{self.line_item}'
    
# ========================================================
# Attributes_Order model
# ========================================================
class OrderAttributes(models.Model):
    order_id = models.CharField(max_length=200, primary_key=True)
    attr_data = models.JSONField(null=True, blank=True)

    class Meta:
        db_table = 'Attributes_Order'

    constraints = [
            models.UniqueConstraint(fields=['order_id'], name='Attributes_Order_PK')
        ]
 
    def __str__(self):
        return f'{self.order_id}'
 
# ========================================================
# Attributes_Order_Computed model
# ========================================================
#class ComputedOrderAttributes(models.Model):
#   order_id = models.CharField(max_length=200, primary_key=True)
#   attr_data = models.JSONField()
#
#   class Meta:
#       db_table = 'Attributes_Order_Computed'
#
#   constraints = [
#           models.UniqueConstraint(fields=['order_id'], name='Attributes_Order_Computed_PK')
#       ]
#
#   def __str__(self):
#       return f'{self.order_id}'

# ========================================================
# Attributes_Line model
# ========================================================
class LineAttributes(models.Model):
    order_id = models.CharField(max_length=200)
    line_id = models.CharField(max_length=200)
    attr_data = models.JSONField(null=True, blank=True)

    class Meta:
        db_table = 'Attributes_Line'

    constraints = [
            models.UniqueConstraint(fields=['order_id', 'line_id'], name='Attributes_Order_PK')
        ]
 
    def __str__(self):
        return f'{self.order_id}-{self.line_id}'
 
# ========================================================
# Attributes_Line_Computed model
# ========================================================
#class ComputedOrderAttributes(models.Model):
#   order_id = models.ForeignKey(MTO_OrderData, on_delete=models.CASCADE)
#   line_id = models.ForeignKey(MTO_OrderData, on_delete=models.CASCADE)
#   attr_data = models.JSONField()
#
#   class Meta:
#       db_table = 'Attributes_Line_Computed'
#
#   constraints = [
#           models.UniqueConstraint(fields=['order_id', 'line_id'], name='Attributes_Line_Computed_PK')
#       ]
#
#   def __str__(self):
#       return f'{self.order_id}'

# ========================================================
# BMReport_Remarks model
# ========================================================
class BMReportRemarks(models.Model):

    order_id = models.CharField(max_length=200)
    line_id = models.CharField(max_length=200)
    remark = models.CharField()
    added_on = models.DateField()
    added_by = models.CharField(max_length=200)

    class Meta:
        db_table = 'BMReport_Remarks'

    constraints = [
            models.UniqueConstraint(fields=['order_id', 'line_id'], name='BMReport_Remarks_PK')
        ]
 
    def __str__(self):
        return f'{self.order_id}-{self.line_id}'

# ========================================================
# Critical_Files model
# ========================================================
class CriticalFiles(models.Model):

    path = models.CharField(max_length=500)
    file_name = models.CharField(max_length=500)
    file_type = models.CharField(max_length=200)
    is_exists = models.BooleanField()
    resolved_path = models.CharField(max_length=200)
    resolved_file_name = models.CharField(max_length=200)

    class Meta:
        db_table = 'Critical_Files'

    def __str__(self):
        return f'{self.file_name}' # need to cofirm if return is required

# ========================================================
# DailyWorkingCalendar model
# ========================================================
class DailyWorkingCalendar(models.Model):

    lno = models.IntegerField(primary_key=True)
    plant_id = models.IntegerField()
    ccr_id = models.IntegerField()
    working_date = models.DateField()

    class Meta:
        db_table = 'DailyWorkingCalendar'  
 
    def __str__(self):
        return f'{self.lno}'

# ========================================================
# DBRSettings model
# ========================================================
class DBRSettings(models.Model):

    flag = models.CharField(primary_key=True)
    value = models.CharField()
    description = models.CharField(null=True, blank=True)

    class Meta:
        db_table = 'DBR_Settings'  
 
    def __str__(self):
        return f'{self.flag}'

# ========================================================
# DDQMultiStage model
# ========================================================
class DDQMultiStage(models.Model):

    order_id = models.CharField(primary_key=True)
    stage_status = models.IntegerField()
    expected_due_date = models.DateField()
    tentative_due_date = models.DateField(null=True, blank=True)

    class Meta:
        db_table = 'DDQ_MultiStage'  
 
    def __str__(self):
        return f'{self.flag}'

# ========================================================
# DDQChangesLog model
# ========================================================
class DDQChangesLog(models.Model):

    order_id = models.CharField()
    line_id = models.CharField()
    org_due_date = models.DateField()
    is_unscheduled = models.BooleanField(default=b'\x00')
    is_due_date_changed = models.BooleanField(default=b'\x00')
    user_name = models.CharField(max_length=200)
    updated_on = models.DateTimeField()

    class Meta:
        db_table = 'DDQChanges_Log'  
 
    def __str__(self):
        return f'{self.order_id}-{self.line_id}'

# ========================================================
# FOLData model
# ========================================================
class FOL_Data(models.Model):

    ccr_id = models.IntegerField(primary_key=True)
    fol_end_date = models.DateField()
    occupied_qty_in_units = models.DecimalField(max_digits=13, decimal_places=2, null=True)
    occupied_qty_in_mins = models.DecimalField(max_digits=13, decimal_places=2, null=True)
    fol_in_days = models.DecimalField(max_digits=13, decimal_places=2, default = Decimal('0.00'))
    stpl_in_days = models.DecimalField(max_digits=13, decimal_places=2, default = Decimal('0.00'))

    class Meta:
        db_table = 'FOL_Data'  
 
    def __str__(self):
        return f'{self.ccr_id}'

# ========================================================
# HolidayCalendar model
# ========================================================
class HolidayCalendar(models.Model):

    plant_id = models.IntegerField()
    ccr_id = models.IntegerField() 
    holiday_date = models.DateField()

    class Meta:
        db_table = 'Holiday_Calendar'

    constraints = [
        models.UniqueConstraint(fields=['plant_id', 'ccr_id', 'holiday_date'], name='PlantHolidayList_PK')
    ]   
 
    def __str__(self):
        return f'{self.plant_id}-{self.ccr_id}-{self.holiday_date}'


# ========================================================
# InputTableList model
# ========================================================
class InputTableList(models.Model):

    database_name = models.CharField()
    tbl_name = models.CharField() 
    condition = models.CharField()

    class Meta:
        db_table = 'InputTable_List'
 
    def __str__(self):
        return f'{self.database_name}-{self.tbl_name}'

# ========================================================
# LineCCRDetails model
# ========================================================
class LineCCRDetails(models.Model):

    order_id = models.IntegerField()
    line_id = models.IntegerField()
    item_grp = models.CharField(max_length=200)
    route_id = models.IntegerField()
    ccr_id = models.IntegerField()
    pending_ccr_qty = models.DecimalField(max_digits=13, decimal_places=2, default = Decimal('0.00'))
    order_load = models.DecimalField(max_digits=13, decimal_places=2, default = Decimal('0.00'))

    class Meta:
        db_table = 'Line_CCR_Details'
 
    def __str__(self):
        return f'{self.order_id}-{self.line_id}' 

# ========================================================
# CCRItemTypeMapping model
# ========================================================
class CCRItemTypeMapping(models.Model):
    ccr_id = models.IntegerField()
    item_type = models.CharField(max_length=200)
    touch_time_in_mins = models.IntegerField()

    class Meta:
        db_table = 'Map_CCR_ItemType'

    constraints = [
            models.UniqueConstraint(fields=['ccr_id', 'item_type'], name='Map_CCR_ItemType_PK')
        ]
 
    def __str__(self):
        return f'{self.ccr_id}-{self.item_type}-{self.touch_time_in_mins}' 

# ========================================================
# OrderStageMapping model
# ========================================================
class OrderStageMapping(models.Model):

    plant_id = models.IntegerField()
    dept_id = models.IntegerField()
    stage_id = models.IntegerField()

    class Meta:
        db_table = 'Map_Order_Stage'

    constraints = [
            models.UniqueConstraint(fields=['plant_id', 'dept_id', 'stage_id'], name='Map_Order_Stage_PK')
        ]
 
    def __str__(self):
        return f'{self.plant_id}-{self.dept_id}-{self.stage_id}'

# ========================================================
# UserPlantDeptMapping model
# ========================================================
class UserPlantDeptMapping(models.Model):

    plant_id = models.IntegerField()
    dept_id = models.IntegerField()
    user_name = models.CharField(max_length=200)

    class Meta:
        db_table = 'Map_User_Plant_Dept'
 
    def __str__(self):
        return f'{self.plant_id}-{self.dept_id}-{self.user_name}'

# ========================================================
# BufferMaster model
# ======================================================== 
class BufferMaster(models.Model):
    buffer_id = models.IntegerField(primary_key=True)
    buffer_code = models.CharField(max_length=100)
    buffer_desc = models.CharField(max_length=200)
    buffer_size = models.IntegerField()
    SLT = models.IntegerField() 
    MLT = models.IntegerField() 
    is_blue = models.BooleanField(db_default=False)
    is_prod_buff = models.BooleanField(db_default=False)
    is_proc_buff = models.BooleanField(db_default=False)
    is_valid = models.BooleanField(default=True)
 
    class Meta:
        db_table = 'Master_Buffer'

    constraints = [
            models.UniqueConstraint(fields=['buffer_id', 'buffer_code'], name='Master_Buffer_PK')
        ]
 
    def __str__(self):
        return f'{self.buffer_id}-{self.buffer_code}'

# ========================================================
# CCR Group Master model
# ========================================================
 
class CCRGroupMaster(models.Model):
    ccr_group_id = models.IntegerField(primary_key=True)
    ccr_group_code = models.CharField(max_length=100)
    ccr_group_name = models.CharField(max_length=200)
    is_valid = models.BooleanField(default=True)
 
    class Meta:
        db_table = 'Master_CCRGroup'
        
    constraints = [
            models.UniqueConstraint(fields=['ccr_group_id', 'ccr_group_code'], name='Master_CCRGroup_PK')
        ]
 
    def __str__(self):
        return f'{self.ccr_group_id}-{self.ccr_group_code}'

# ========================================================
# PlantMaster model
# ========================================================
 
class PlantMaster(models.Model):
    plant_id = models.IntegerField(primary_key=True)
    plant_code = models.CharField(max_length=100)
    plant_name = models.CharField(max_length=200)
    is_valid = models.BooleanField(default=True)
 
    class Meta:
        db_table = 'Master_Plant'

    constraints = [
            models.UniqueConstraint(fields=['plant_id', 'plant_code'], name='Master_Plant_PK')
        ]
 
    def __str__(self):
        return f'{self.plant_id}-{self.plant_code}'

# ========================================================
# CCRMaster model
# ======================================================== 
class CCRMaster(models.Model):
    ccr_id = models.IntegerField(primary_key=True)
    ccr_group = models.ForeignKey(CCRGroupMaster, on_delete=models.CASCADE, related_name='Master_CCRGroup')
    plant = models.ForeignKey(PlantMaster, on_delete=models.CASCADE, related_name='Master_Plant')
    ccr_code = models.CharField(max_length=100)
    ccr_name = models.CharField(max_length=200)    
    capacity_per_day = models.DecimalField(max_digits=13, decimal_places=2)
    working_hours_per_day = models.DecimalField(max_digits=13, decimal_places=2)
    schedule_horizon = models.IntegerField()
    fol_horizon = models.IntegerField()
    residual_buffer = models.DecimalField(max_digits=13, decimal_places=2) 
    ccr_attr1 = models.CharField(max_length=200)
    ccr_attr2 = models.CharField(max_length=200)
    ccr_attr3 = models.CharField(max_length=200)
    ccr_attr4 = models.CharField(max_length=200)
    ccr_attr5 = models.CharField(max_length=200)
    ccr_attr6 = models.CharField(max_length=200)
    ccr_attr7 = models.CharField(max_length=200)
    ccr_attr8 = models.CharField(max_length=200)
    ccr_attr9 = models.CharField(max_length=200)
    ccr_attr10 = models.CharField(max_length=200)
    is_valid = models.BooleanField(db_default=True)
 
    class Meta:
        db_table = 'Master_CCR'

    constraints = [
            models.UniqueConstraint(fields=['ccr_id', 'ccr_code','ccr_group'], name='Master_CCR_PK')
        ]
 
    def __str__(self):
        return f'{self.ccr_id}-{self.ccr_code}'

# ========================================================
# DeptMaster model
# ========================================================
class DeptMaster(models.Model):
    dept_id = models.IntegerField(primary_key=True)
    dept_code = models.CharField(max_length=100)
    dept_name = models.CharField(max_length=200)
    is_valid = models.BooleanField(default=True)
    need_confirmation = models.BooleanField(default=False)
 
    class Meta:
        db_table = 'Master_Dept'

    constraints = [
            models.UniqueConstraint(fields=['dept_id', 'dept_code'], name='Master_Dept_PK')
        ]
 
    def __str__(self):
        return f'{self.dept_id}-{self.dept_code}-{self.dept_name}'

# ========================================================
# OrderStageMaster model
# ========================================================
class OrderStageMaster(models.Model):
    stage_id = models.IntegerField(primary_key=True)
    stage_desc = models.CharField(max_length=300)
 
    class Meta:
        db_table = 'Master_OrderStage'

    constraints = [
            models.UniqueConstraint(fields=['stage_id', 'stage_desc'], name='Master_OrderStage_PK')
        ]
 
    def __str__(self):
        return f'{self.stage_id}-{self.stage_desc}'

# ========================================================
# ReasonMaster model
# ========================================================
class ReasonMaster(models.Model):
    reason_code = models.IntegerField(primary_key=True)
    reason_desc = models.CharField(max_length=200)
    display_desc = models.CharField(max_length=200)
    type = models.CharField(max_length=100)
 
    class Meta:
        db_table = 'Master_Reason'

    constraints = [
            models.UniqueConstraint(fields=['reason_code', 'reason_desc'], name='Master_Reason_PK')
        ]
 
    def __str__(self):
        return f'{self.reason_code}-{self.reason_desc}'


# ========================================================
# RouteMaster model
# ========================================================
class Master_Route(models.Model):
    route_id = models.IntegerField(primary_key=True)
    route_code = models.CharField(max_length=100)
    route_name = models.CharField(max_length=200)
 
    class Meta:
        db_table = 'Master_Route'

    constraints = [
            models.UniqueConstraint(fields=['route_id', 'route_code'], name='Master_Route_PK')
        ]
 
    def __str__(self):
        return f'{self.route_code}-{self.route_name}'

# ========================================================
# PlantHolidayList model
# ========================================================
class PlantHolidayList(models.Model):

    plant_id = models.IntegerField()
    ccr_id = models.IntegerField()
    is_week_day = models.BooleanField(default=b'\x00')
    day_of_week = models.CharField(max_length=200, blank=True)    
    holiday_start_date = models.DateField()
    holiday_end_date = models.DateField()
    is_working_day = models.BooleanField(default= b'\x00')    
    description = models.CharField(max_length=200, blank=True)

    class Meta:
        db_table = 'Plant_Holiday_List'   
 
    def __str__(self):
        return f'{self.plant_id}-{self.ccr_id}'

# ========================================================
# PlantMaster model
# ========================================================

class PlantMaster(models.Model):
    plant_id = models.IntegerField(primary_key=True)
    plant_code = models.CharField(max_length=100)
    plant_name = models.CharField(max_length=200)
    is_valid = models.BooleanField(default= b'\x01')

    class Meta:
        db_table = 'Master_Plant'
 
    def __str__(self):
        return f'{self.plant_id}'

# ========================================================
# CCR Group Master model
# ========================================================

class CCRGroupMaster(models.Model):
    ccr_group_id = models.IntegerField(primary_key=True)
    ccr_group_code = models.CharField(max_length=100)
    ccr_group_name = models.CharField(max_length=200)
    is_valid = models.BooleanField(default= b'\x01')

    class Meta:
        db_table = 'Master_CCRGroup'
 
    def __str__(self):
        return f'{self.ccr_group_id}'

# ========================================================
# CCRMaster model
# ========================================================
 
class CCRMaster(models.Model):
    ccr_id = models.IntegerField(primary_key=True)
    plant = models.ForeignKey(PlantMaster, on_delete=models.CASCADE, related_name='plant_master')
    ccr_group = models.ForeignKey(CCRGroupMaster, on_delete=models.CASCADE, related_name='ccr_group_master')
    ccr_code = models.CharField(max_length=100)
    ccr_name = models.CharField(max_length=100)
    is_valid = models.BooleanField()
    capacity_per_day = models.FloatField()
    working_hrs_per_day = models.FloatField()
    schedule_horizon = models.IntegerField()
    fol_horizon = models.IntegerField()
    residual_buffer = models.FloatField()
    user_name = models.CharField(max_length=100)
    is_approved = models.BooleanField( null=True)

    class Meta:
        db_table = 'Master_CCR'
 
    def __str__(self):
        return f'{self.ccr_id}'



# ========================================================
# MTAGITData model
# ========================================================
class MTAGITData(models.Model):

    sku_code = models.CharField(max_length=200)
    wh_code = models.CharField(max_length=200)
    git = models.IntegerField()
    
    class Meta:
        db_table = 'MTA_GITData'   
 
    def __str__(self):
        return f'{self.sku_code}-{self.wh_code}-{self.git}'

# ========================================================
# MTAOrderData model
# ========================================================
class MTAOrderData(models.Model):

    order_id = models.CharField(max_length=200)
    order_date = models.DateField()
    bpp = models.DecimalField(max_digits=13, decimal_places=2)
    color = models.CharField(max_length=10)
    sku_code = models.CharField(max_length=100)
    wh_code = models.CharField(max_length=100)
    total_pending_qty = models.DecimalField(max_digits=13, decimal_places=2)
    plant = models.ForeignKey(PlantMaster, related_name='Master_Plant')

    class Meta:
        db_table = 'MTA_OrderData'   
 
    def __str__(self):
        return f'{self.order_id}'

# ========================================================
# MTAOrderDataRaw model
# ========================================================
class MTAOrderDataRaw(models.Model):

    order_id = models.CharField(max_length=200)
    line_key= models.CharField(max_length=200)
    order_key = models.CharField(max_length=200)
    order_date = models.CharField(max_length=200)
    sku_code = models.CharField(max_length=200)
    wh_code = models.CharField(max_length=200)
    total_pending_qty = models.CharField(max_length=200)
    route_id = models.CharField(max_length=200)
    ccr = models.CharField(max_length=200)
    plant = models.CharField(max_length=200)
    item_group = models.CharField(max_length=200)
    dept = models.CharField(max_length=200)
    c01 = models.CharField(max_length=200)
    c02 = models.CharField(max_length=200)
    c03 = models.CharField(max_length=200)
    c04 = models.CharField(max_length=200)
    c05 = models.CharField(max_length=200)
    c06 = models.CharField(max_length=200)
    c07 = models.CharField(max_length=200)
    c08 = models.CharField(max_length=200)
    c09 = models.CharField(max_length=200)
    c10 = models.CharField(max_length=200)
    c11 = models.CharField(max_length=200)
    c12 = models.CharField(max_length=200)
    c13 = models.CharField(max_length=200)
    c14 = models.CharField(max_length=200)
    c15 = models.CharField(max_length=200)
    c16 = models.CharField(max_length=200)
    c17 = models.CharField(max_length=200)
    c18 = models.CharField(max_length=200)
    c19 = models.CharField(max_length=200)
    c20 = models.CharField(max_length=200)

    class Meta:
        db_table = 'MTA_OrderDataRaw'   
 
    def __str__(self):
        return f'{self.order_id}-{self.line_key}'
# ========================================================
# MTAStockData model
# ========================================================
class MTAStockData(models.Model):

    sku_code = models.CharField(max_length=100)
    wh_code = models.CharField(max_length=100)
    norm = models.IntegerField()
    closing_stock = models.IntegerField()
    time_buffer = models.IntegerField()
    virtual_norm = models.IntegerField()
    blue_req = models.IntegerField()

    class Meta:
        db_table = 'MTA_StockData'   
 
    def __str__(self):
        return f'{self.sku_code}-{self.wh_code}'

# ========================================================
# MTO_LineItemData model
# ========================================================
class MTOLineItemData(models.Model):
    order_id = models.CharField(max_length=200)
    line_id = models.CharField(max_length=200)
    item_code = models.CharField(max_length=200)
    item_desc = models.CharField(max_length=200, null=True, blank=True)
    plant_id = models.IntegerField() 
    dept_id = models.IntegerField(null=True, blank=True)
    major_id = models.IntegerField(null=True, blank=True)
    minor_id = models.IntegerField(null=True, blank=True)
    total_qty = models.DecimalField(max_digits=13, decimal_places=3, null=True, blank=True)
    pending_qty = models.DecimalField(max_digits=13, decimal_places=3, null=True, blank=True)
    pending_ccr_qty = models.DecimalField(max_digits=13, decimal_places=3, null=True, blank=True)
    ccr = models.ForeignKey(CCRMaster, on_delete=models.CASCADE, related_name='Master_CCR')
    line_entry_date = models.DateField() # dont want nullable
    is_finished = models.BooleanField(default=False) # default value needs to be zero
    order_value = models.DecimalField(max_digits=13, decimal_places=2, null=True, blank=True)

    class Meta:
        db_table = 'MTO_LineItemData'
        constraints = [
            models.UniqueConstraint(fields=['order_id', 'line_id'], name='MTO_LineItemData_PK')
        ]
 
    def __str__(self):
        return f'{self.order_id}-{self.line_item}'

# ========================================================
# MTOOrderData model
# ========================================================
class MTOOrderData(models.Model):
    order_id = models.CharField(max_length=200, primary_key=True)
    prod_buff_id = models.IntegerField()    
    prod_buff_date = models.DateField(null=True, blank=True)
    proc_rope_id = models.IntegerField(null=True, blank=True)
    proc_rope_date = models.DateField(null=True, blank=True)
    due_date = models.DateField(null=True, blank=True)
    planned_release_date = models.DateField(null=True, blank=True)
    actual_released_date = models.DateField(null=True, blank=True)
    order_entry_date = models.DateField()
    pre_order_buffer_size = models.IntegerField(null=True, blank=True)
    post_order_buffer_size = models.IntegerField(null=True, blank=True)
    bpp = models.FloatField(null=True, blank=True)
    color = models.CharField(max_length=20, null=True, blank=True)
    delay_days = models.IntegerField(null=True, blank=True)
    is_rm_released = models.BinaryField(max_length=1, db_default=0)
    can_finish_from_ui = models.BinaryField(max_length=1, db_default=0)
    is_manual_buffer_assigned = models.BinaryField(max_length=1)
    expected_due_date = models.DateField(null=True, blank=True)
    cust_code = models.CharField(max_length=20, null=True, blank=True)
    order_clearance_flag = models.CharField(max_length=1)
    order_value = models.DecimalField(max_digits=13, decimal_places=2, null=True, blank=True)
    class Meta:
        db_table = 'MTO_OrderData'
 
    def __str__(self):
        return f'Order {self.order_id}'

# ========================================================
# OrderDataProcessed model
# ========================================================
class OrderDataProcessed(models.Model):
    order_id = models.CharField(max_length=200)
    line_id = models.CharField(max_length=200)
    order_key = models.CharField(max_length=200)
    item_code = models.CharField(max_length=100)
    item_desc = models.CharField(max_length=200)
    item_group = models.CharField(max_length=100)
    route_id = models.IntegerField()
    ccr = models.CharField(max_length=100)
    proc_rope = models.CharField(max_length=100)
    prod_buff = models.CharField(max_length=100)
    total_qty = models.DecimalField(max_digits=13, decimal_places=2)
    pending_qty = models.DecimalField(max_digits=13, decimal_places=2)
    pending_ccr_qty = models.DecimalField(max_digits=13, decimal_places=2)
    expected_due_date = models.CharField(max_length=200)
    vf_due_date = models.CharField(max_length=200)
    pre_order_buffer_size = models.CharField(max_length=200)
    post_order_buff_size = models.CharField(max_length=200)
    cust_code = models.CharField(max_length=200)
    cust_name = models.CharField(max_length=200)
    dept = models.CharField(max_length=200)
    plant = models.CharField(max_length=200)
    can_finish_from_ui = models.CharField(max_length=200)
    c01 = models.CharField(max_length=200)
    c02 = models.CharField(max_length=200)
    c03 = models.CharField(max_length=200)
    c04 = models.CharField(max_length=200)
    c05 = models.CharField(max_length=200)
    c06 = models.CharField(max_length=200)
    c07 = models.CharField(max_length=200)
    c08 = models.CharField(max_length=200)
    c09 = models.CharField(max_length=200)
    c10 = models.CharField(max_length=200)
    c11 = models.CharField(max_length=200)
    c12 = models.CharField(max_length=200)
    c13 = models.CharField(max_length=200)
    c14 = models.CharField(max_length=200)
    c15 = models.CharField(max_length=200)
    c16 = models.CharField(max_length=200)
    c17 = models.CharField(max_length=200)
    c18 = models.CharField(max_length=200)
    c19 = models.CharField(max_length=200)
    c20 = models.CharField(max_length=200)
    order_value = models.DecimalField(max_digits=13, decimal_places=2, null=True, blank=True)
    class Meta:
        db_table = 'OrderData_Processed'
 
    def __str__(self):
        return f'Order {self.order_id}'
