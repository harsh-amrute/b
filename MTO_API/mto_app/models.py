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

    class Meta:
        db_table = 'Projection_Order'
 
    def __str__(self):
        return f'BOM {self.order_id}' 


# ========================================================
# Projection_OrderDetails model
# ========================================================
class ProjectionOrderDetails(models.Model):
    order_id = models.CharField(max_length=200) 
    line_item = models.CharField(max_length=200)
    plant_code = models.CharField(max_length=50, null=True, blank=True)
    item_code = models.CharField(max_length=50, null=True, blank=True)
    order_date = models.CharField(max_length=50, null=True, blank=True)
    order_delivery_date = models.CharField(max_length=50, null=True, blank=True)
    quantity = models.DecimalField(max_digits=13, decimal_places=3, null=True, blank=True)
    dispatch_quantity = models.DecimalField(max_digits=13, decimal_places=3, null=True, blank=True)
    balance_order_qty = models.DecimalField(max_digits=13, decimal_places=3, null=True, blank=True)
    order_value = models.DecimalField(max_digits=13, decimal_places=3, null=True, blank=True)
 
    class Meta:
        db_table = 'Projection_Order_Details'
        constraints = [
            models.UniqueConstraint(fields=['order_id', 'line_item'], name='pk_projectionorderdata')
        ]
 
    def __str__(self):
        return f'{self.order_id} - {self.line_item}'
    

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
    bom_srl_no = models.ForeignKey(BOMHeader, on_delete=models.CASCADE)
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

    class Meta:
        db_table = 'Batchwise_ComponentAllocation'
        constraints = [
            models.UniqueConstraint(fields=['srl_no', 'order_id', 'line_item'], name='componentallocation_batchwise_pkey')
        ]

    def __str__(self):
        return f'{self.srl_no} - {self.order_id} - {self.line_item}'
  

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


# ========================================================
# MTO_OrderData model
# ========================================================
class MTOOrderData(models.Model):
    order_id = models.CharField(max_length=200, primary_key=True)
    prod_buff_id = models.IntegerField()
    due_date = models.DateField(null=True, blank=True)
    prod_buff_date = models.DateField(null=True, blank=True)
    proc_rope_id = models.IntegerField(null=True, blank=True)
    proc_rope_date = models.DateField(null=True, blank=True)
    planned_release_date = models.DateField(null=True, blank=True)
    actual_released_date = models.DateField(null=True, blank=True)
    order_entry_date = models.DateField()
    bpp = models.FloatField(null=True, blank=True)
    color = models.CharField(max_length=20, null=True, blank=True)
    delay_days = models.IntegerField(null=True, blank=True)
    is_rm_released = models.BinaryField(max_length=1)
    can_finish_from_ui = models.BinaryField(max_length=1)
    is_manual_buffer_assigned = models.BinaryField(max_length=1)
    expected_due_date = models.DateField(null=True, blank=True)
    cust_code = models.CharField(max_length=20, null=True, blank=True)
    order_clearance_flag = models.CharField(max_length=1)
 
    class Meta:
        db_table = 'MTO_OrderData'
 
    def __str__(self):
        return f'Order {self.order_id}'
    
 