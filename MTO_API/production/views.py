from decimal import ROUND_HALF_UP, Decimal
from functools import reduce

import math
from operator import and_, or_,itemgetter
from mto_app.models import (BatchwiseOrderAllocation, BatchwiseProductionComponentAllocation, BatchwiseProductionOrderAllocation, BatchwiseProductionSimulationComponentAllocation, 
CCRMaster, CCRUtilizationHistory, CalculateBOMRequirement, CalculateProductionBOMRequirement, CloseTypeMaster, EcoStock, ExcludedOrders, FOL_Data, CCRItemTypeMapping, BufferItemTypeMapping, FreeRMStock, MTAStockGITData, OrderData, OrderBufferMapping ,
DDQChangesLog, OrderHistory,BatchwiseComponentAllocation,ComputedOrderAttributes,BufferMaster,RouteMaster, SimulationConfiguration, LineCCRDetails,CCRGroupMaster,RouteDetails,ItemMaster,
DailyWorkingCalendar,ItemDeptMapping,MasterItemProductionBatchsize,Order_WIPDetails,DBRSettings,DeptMaster,BMReportRemarks,OverallBMReport,CustomerMaster,ComputedLineAttributes,
ClosedOrders, AllocationSequence,Closed_Order_WIPDetails,OrderBatchDetails,BMReportAnalytics,PlantMaster, ProjectionOrder, OrderwiseFolGap)
import logging
from drf_yasg.utils import swagger_auto_schema
from rest_framework.views import APIView
from rest_framework import status
from drf_yasg import openapi
from mto_app.common.commonfunctions import (ExcelExportData, api_response, CustomPagination, color_mapping, filter_order_data_by_params,filter_buffer_data_by_params,
filter_overall_bm_report_data_by_params,get_item_batchsize,filer_order_wip_by_params,filter_attribute_data_by_params, 
getOTIFStatusValue,DataPermissionFilter,GetUserDetails,DataPermissionFilterForOrderData , get_order_information , get_pagewise_data,CustomExcelExport,get_ccr_fol_gap,get_ccr_fol_gap_mapping)
from django.db.models import Q, F,Count, Sum,Case,When,IntegerField,Max, ExpressionWrapper, DurationField,Min,OuterRef, Subquery, Value, CharField, Exists, DecimalField
from datetime import date,timedelta,datetime
from django.db import transaction
from mto_app.common.commonfunctions import fetch_leaf_nodes,calculate_quartiles_and_whiskers , MTOPagination
from collections import defaultdict
from dateutil.relativedelta import relativedelta
import numpy as np
from mto_app.utils import  OTIFTags, DBR_Settings, eReportName, eChildName
from django.db.models.functions import Coalesce
import pandas as pd
#Create your views here.

logger = logging.getLogger(__name__)

class UpdateOrderDueDateView(APIView):
    @swagger_auto_schema(
        operation_description="Order Rescheduling - Overwrite Due Date or Unschedule Orders",
        request_body=openapi.Schema(
            type=openapi.TYPE_ARRAY,
            items=openapi.Schema(
                type=openapi.TYPE_OBJECT,
                properties={
                    'unm': openapi.Schema(type=openapi.TYPE_STRING, description='User name'),
                    'isUnSch': openapi.Schema(type=openapi.TYPE_INTEGER, description='Operation Type - whether Unschedule or not'),
                    'ordData':  openapi.Schema(
                        type=openapi.TYPE_ARRAY,
                        items=openapi.Schema(
                            type=openapi.TYPE_OBJECT,
                            properties={
                                'ok': openapi.Schema(type=openapi.TYPE_STRING, description='Order Key'),
                                'dd': openapi.Schema(type=openapi.TYPE_STRING, format=openapi.FORMAT_DATE, description='Due Date'),
                                'r': openapi.Schema(type=openapi.TYPE_STRING, description='Reason')
                            },
                            required=['ok', 'r']
                        )
                    )
                },
                required=['unm', 'isUnSch', 'ordData']
            )
        ),
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No data Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )

    def put(self, request):
        try:
            logger.info("Order Rescheduling Processing started")

            for data in request.data.get('data'):
                user_name = data.get('unm')
                isUnScheduled = data.get('isUnSch')
                orders_to_be_rescheduled = data.get('ordData', [])
            logger.info('Read parameters for API')

            if not isinstance(orders_to_be_rescheduled, list):
                return api_response({"error": "Expected a list of JSON objects"}, status=status.HTTP_400_BAD_REQUEST)
            
            order_key_list = [order['ok'] for order in orders_to_be_rescheduled]

            order_data_instances = OrderData.objects.filter(order_key__in=order_key_list)
            logger.info('Order key list formed and fetched corresponding orderData instances')

            # Fetch buffer details for orders
            order_buffer_data_instances = OrderBufferMapping.objects.filter(order__in = order_key_list)
            logger.info('Fetched buffer details for orders')

            #get AutoRelease falg value to set IsRMReleased value
            auto_release = DBRSettings.objects.filter(flag = 'AutoRelease').values('value')
            logger.info('AutoRelease flag value fetched')
            orders_to_update = []
            orders_log_instances = []
            order_buffer_date_to_update = []
            if isUnScheduled: #Unschedule Orders
                logger.info('Unscheduling Orders started')               

                # collect order data for updating buffer dates                
                for order in order_buffer_data_instances:
                    order.buffer_date = None
                    order_buffer_date_to_update.append(order)
                logger.info('collected order buffer date data to be updated')
 
                #create orderKey and reason dict
                order_reason_dict = {order['ok']:order['r'] for order in orders_to_be_rescheduled}
                logger.info('Order key and reason dictionary created')               

                #loop thorugh order_data_instances
                for order in order_data_instances:
                    #get DDQ change log data first as later due date is assigned to none and change log requires org DD
                    key = order.order_key
                    order_log_instance = DDQChangesLog(order=order,org_due_date=order.due_date,is_unscheduled=True,is_due_date_changed=False,user_name=user_name, updated_on = datetime.now(),reason = order_reason_dict.get(key))
                    orders_log_instances.append(order_log_instance)
 
                    # re-initialize orderdata fields
                    order.due_date = None
                    order.actual_released_date = None
                    order.planned_release_date = None
                    order.color = None
                    order.bpp = None
                    order.pre_order_buffer_size = None
                    order.post_order_buffer_size = None
                    order.is_rm_released = auto_release
                    order.is_line_finished =  False
                    order.computed_dd = None
                    order.scheduled_on = None
                    order.major_reason = None
                    order.minor_reason = None
                    order.order_stage =  None
                    order.delay_days = None


                    orders_to_update.append(order)
                logger.info('collected order data to be updated')


                fields_to_update = {
                                        'due_date',
                                        'planned_release_date',
                                        'actual_released_date',
                                        'color',
                                        'bpp',
                                        'pre_order_buffer_size',
                                        'post_order_buffer_size',
                                        'is_rm_released',
                                        'is_line_finished',
                                        'computed_dd',
                                        'scheduled_on',
                                        'major_reason',
                                        'minor_reason',
                                        'order_stage',
                                        'delay_days'
                                    }
                logger.info('created list of fields to be updated in orderData table')
 
                with transaction.atomic():
                    OrderData.objects.bulk_update(orders_to_update, fields_to_update)
                    OrderBufferMapping.objects.bulk_update(order_buffer_date_to_update,['buffer_date'])
                    OverallBMReport.objects.filter(order_key__in=order_key_list).delete()
                    DDQChangesLog.objects.bulk_create(orders_log_instances)

                    update_order_wip_data_view = UpdateOrderWIPDataView()
                    update_order_wip_data_request_data = {'order_keys': order_key_list}
                    update_order_wip_data_request = request._request  
                    update_order_wip_data_request.POST = update_order_wip_data_request.POST.copy()
                    update_order_wip_data_request.POST.update(update_order_wip_data_request_data)
                    update_order_wip_data_request.GET = update_order_wip_data_request.GET.copy()
                    update_order_wip_data_request.GET['unscheduled'] = 1
                    update_order_wip_data_response = update_order_wip_data_view.put(request=update_order_wip_data_request)
                    if update_order_wip_data_response.status_code != status.HTTP_200_OK:
                        raise Exception("Order WIP Data updation failed")
                    
                    fol_api_view = UpdateFOLandSTPL()
                    fol_request = request
                    fol_response = fol_api_view.put(request=fol_request)
                    if fol_response.status_code != status.HTTP_200_OK:
                        raise Exception("FOl update data failed")
                    
                    logger.info('Unschedule data updated in Order Data table and log data inserted')
 
            else: #Overwrite DD
                logger.info('Overwrite order Due Date started')
                order_requestData_dict = {order['ok']:{ 'dd':order['dd'], 'r':order['r']} for order in orders_to_be_rescheduled} 
                logger.info('order_requestData_dict formed')
                for order in order_data_instances:
                    key = order.order_key
                    requestData =  order_requestData_dict.get(key)
                    #get DDQ chnage log data first as later due date is assigned to new dd and change log requires org DD
                    order_log_instance = DDQChangesLog(order=order,org_due_date=order.due_date,is_unscheduled=False,is_due_date_changed=True,user_name=user_name, updated_on = datetime.now(), reason = requestData['r'])
                    orders_log_instances.append(order_log_instance)
                    logger.info('DDQ log change data collected')

                    ccr_id_list = LineCCRDetails.objects.filter(order = order.order_key).values('ccr_id')
                    logger.info('Fetched CCR ids for order from LineCCR Details table')
                    order_ccr_fol_data = FOL_Data.objects.filter(ccr_id__in = ccr_id_list).values('ccr_id','fol_in_days')
                    logger.info('Fetched Fetched FOL Data for CCRs of order')
                    max_fol_in_days = order_ccr_fol_data.aggregate(Max('fol_in_days'))['fol_in_days__max']
                    logger.info('Max FOL calculated')
                    ccr_with_max_fol = order_ccr_fol_data.filter(fol_in_days=max_fol_in_days).first()
                    logger.info('Get CCR with max FOL')
                    #get DD index considering daily working calendar of Max FOL CCR
                    daily_working_calendar = DailyWorkingCalendar.objects.filter(ccr_id = ccr_with_max_fol['ccr_id'], working_date__lte = requestData['dd']).values('working_date','ccr_id','lno')
                    logger.info('fetched daily working calendar for Max-FOL CCR for working dates less than or equal to requsted DD')
                    # if DD index not avilable get Index of earlier working date
                    dd_index = daily_working_calendar.filter(working_date = requestData['dd'])[0]['lno']
                    order_buffer_data = order_buffer_data_instances.filter(order = order.order_key).prefetch_related('buffer').prefetch_related('buffer__buffer_type').values('order_id','buffer_id','buffer__buffer_size','buffer__buffer_type__buffer_type')
                    logger.info('Get Oder buffer data from OrderBufferMapping into order_buffer_data')
                    prod_buff_size = 0
                    proc_buff_size = 0
                    for order_buffer in order_buffer_data:
                        typeName = order_buffer['buffer__buffer_type__buffer_type'].lower()
                        if 'prod' in typeName:
                            prod_buff_size = order_buffer['buffer__buffer_size']
                            prod_buff_date_data = daily_working_calendar.filter(lno = (dd_index - prod_buff_size +1))[0]
                            order_buff_map_instance = order_buffer_data_instances.filter(order = order.order_key, buffer_id = order_buffer['buffer_id'])[0]
                            logger.info('Get OrderBufferMapping instance for ',prod_buff_date_data)
                            order_buff_map_instance.buffer_date = prod_buff_date_data['working_date']
                            order_buffer_date_to_update.append(order_buff_map_instance)
                        elif 'proc' in typeName:
                            proc_buff_size = order_buffer['buffer__buffer_size']
                            if prod_buff_size == 0:
                                prod_buff_size = order_buffer_data.filter(order_id = order.order_key, buffer__buffer_type__buffer_type__icontains = 'prod')[0]['buffer__buffer_size']
                            proc_buff_date_data = daily_working_calendar.filter(lno = (dd_index - (proc_buff_size + prod_buff_size) + 1))[0]
                            order_buff_map_instance = order_buffer_data_instances.filter(order = order.order_key, buffer_id = order_buffer['buffer_id'])[0]
                            logger.info('Get OrderBufferMapping instance for ',proc_buff_date_data)
                            order_buff_map_instance.buffer_date = proc_buff_date_data['working_date']
                            order_buffer_date_to_update.append(order_buff_map_instance)
                    logger.info('Collected Order buffer data to be upadted')

                    #re-assign feilds in Order Data and push order to array
                    order.planned_release_date = prod_buff_date_data['working_date']
                    order.pre_order_buffer_size = 0
                    order.post_order_buffer_size = 0
                    order.delay_days = 0
                    order.due_date = requestData['dd']
                    order.is_rm_released = auto_release
                    order.is_line_finished = False
                    order.delay_days = 0
                    if auto_release :
                        order.actual_released_date = prod_buff_date_data['working_date']
                    else : 
                        order.actual_released_date = None
                    orders_to_update.append(order)

                fields_to_update_order_data = {
                                        'due_date',
                                        'planned_release_date',
                                        'actual_released_date',
                                        'pre_order_buffer_size',
                                        'post_order_buffer_size',
                                        'delay_days',
                                        'is_rm_released',                                        
                                        'is_line_finished',
                                        'delay_days'
                                    }

                with transaction.atomic():
                    OrderData.objects.bulk_update(orders_to_update, fields_to_update_order_data)
                    OrderBufferMapping.objects.bulk_update(order_buffer_date_to_update,['buffer_date'])
                    DDQChangesLog.objects.bulk_create(orders_log_instances)

                    bpp_request_data = {'orderData': order_key_list}
                    bpp_view = CalculateAndUpdateBufferPenetration()
                    bpp_request = request._request  # Get the original Django request object
                    bpp_request.POST = bpp_request.POST.copy()  # Make the POST data mutable
                    bpp_request.POST.update(bpp_request_data)  # Update the POST data with the new data
                    bpp_response = bpp_view.put(request=bpp_request)
                    if bpp_response.status_code != status.HTTP_200_OK:
                        raise Exception("Buffer penetration Calculation failed")

                    OverallBMReport.objects.filter(order_key__in=order_key_list).delete()
                    bm_report_request_data = {'ok': order_key_list}
                    bm_report_view = CreateOverallBMReportView()
                    bm_report_request = request._request  # Get the original Django request object
                    bm_report_request.POST = bm_report_request.POST.copy()  # Make the POST data mutable
                    bm_report_request.POST.update(bm_report_request_data)  # Update the POST data with the new data
                    bm_response = bm_report_view.post(request=bm_report_request)
                    if bm_response.status_code != status.HTTP_200_OK:
                        raise Exception("Create Overall BM Report Failed")
                    
                    fol_api_view = UpdateFOLandSTPL()
                    fol_request = request
                    fol_response = fol_api_view.put(request=fol_request)
                    if fol_response.status_code != status.HTTP_200_OK:
                        raise Exception("FOl update data failed")

            logger.info('Order Rescheduling data updated successfully')
            return api_response(msg='Order Rescheduling data updated successfully', status_code=status.HTTP_200_OK)

        except Exception as ex:
            transaction.rollback()
            logger.error(f"Exception occurred in Updating Order Due Dates: {str(ex)}")
            return api_response(error=f"Object does not exist: {str(ex)}", status_code=status.HTTP_400_BAD_REQUEST)

class GetOrderReschedulingDataView(APIView):
    pagination_class = CustomPagination

    @swagger_auto_schema(
        operation_description="Get data for Order Rescheduling screen",
        manual_parameters=[
            openapi.Parameter('export', openapi.IN_QUERY, type=openapi.TYPE_INTEGER, description='Excel export parameters'), 
            openapi.Parameter('report_name', openapi.IN_QUERY, type=openapi.TYPE_STRING, description='report name parameter'),
        ],
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No data Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )

    def get(self,request):
        return self.getOrderReschedulingData(request)
    
    def put(self,request):
        return self.getOrderReschedulingData(request,method = 'PUT')

    def getOrderReschedulingData(self, request, method = 'GET'):
        try:
            headers = None
            if method == 'PUT':
                data = request.data
                headers = data.get('headers',{}) if data else None
            else:
                data = None 
            export = request.GET.get('export')
            export_param = bool(int(export)) if export else None
            report_name = request.GET.get('report_name')

            filter_data = request.data

            # Fetch all schedules orders
            scheduledOrders = OrderData.objects.filter(due_date__isnull = False).values(
                'order_id', 'line_id', 'order_key', 'item__attributes', 'item__item_code',
                'item__item_description', 'item__item_type__item_type','item__item_type__item_type_id', 'total_qty',
                'pending_qty', 'pending_ccr_qty', 'plant__plant_id', 'plant__plant_name',
                'dept__dept_id', 'dept__dept_name', 'customer__cust_code',
                'customer__attribute', 'customer__cust_name', 'market_based_order_type',
                'route__route_code', 'route__route_id', 'route__route_name', 'expected_due_date',
                'order_value', 'ccr__ccr_id', 'ccr__ccr_code', 'ccr__ccr_name', 'ccr__capacity_per_day',
                'computed_dd','order_attributes','line_order_attributes','vf_order_type','due_date').order_by('order_key')
            logger.info('All scheduled orders fetched')

            scheduledOrders = filter_order_data_by_params(scheduledOrders, filter_data)
            #prepare order key list
            order_key_list = [order['order_key'] for order in scheduledOrders]
            # Fetch buffer details for scheduled orders
            order_buffer_data = OrderBufferMapping.objects.filter(order__in = order_key_list).prefetch_related('buffer').prefetch_related('buffer__buffer_type').values('order_id','buffer__buffer_size','buffer__buffer_type__buffer_type')
            logger.info('Fetched buffer details for scheduled orders')
            #create orderid bufferData map
            order_id_buffer_map = {}
            if order_buffer_data is not None: #in reality orders cannot be scheduled without Prod buff assigned. this is handled just to void error in api
                for data in order_buffer_data:
                    if data['order_id'] not in order_id_buffer_map:
                        order_id_buffer_map[data['order_id']] = {}
                    typeName = data['buffer__buffer_type__buffer_type'].lower()
                    if 'prod' in typeName:
                        order_id_buffer_map[data['order_id']]['PdSz'] = data['buffer__buffer_size']
                    elif 'proc' in typeName:
                        order_id_buffer_map[data['order_id']]['PcSz'] = data['buffer__buffer_size']
                logger.info('Order id and buffer mapping created')

            #prepare response data
            response_data=[]
            for order in scheduledOrders:
                combined_data = {
                    'oid': order['order_id'],
                    'lid': order['line_id'],
                    'dd' : order['due_date'],
                    'rnm': order['route__route_name'],
                    'odk': order['order_key']
                }

                if order_id_buffer_map and order:
                    buffer_map_value = order_id_buffer_map.get(order['order_key']) 
                    if buffer_map_value is not None:
                        combined_data.update(buffer_map_value)

                response_data.append(combined_data)

            if export_param:
                if report_name and headers:
                    return ExcelExportData(response_data,report_name, eReportName.OrderRescheduling.value, headers)
                else:
                    return api_response(msg=f'report name or header is not provided', status_code=status.HTTP_400_BAD_REQUEST)

            paginator = CustomPagination()
            paginated_response_data = paginator.paginate_queryset(response_data, request)

            logger.info("Returning the paginated response for Get Order Rescheduling view")
            return paginator.get_paginated_response(paginated_response_data, msg="Order Rescheduling data fetched successfully", status_code=status.HTTP_200_OK)

        except Exception as ex:
            logger.error(f"Exception occurred in Get Order Rescheduling Data Response : {str(ex)}")
            return api_response(error=f"Object does not exist GetOrderReschedulingDataView : {str(ex)}", status_code=status.HTTP_400_BAD_REQUEST)

class EnquiryResponseView(APIView):
    pagination_class = CustomPagination

    @swagger_auto_schema(
        operation_description="Get data for Enquiry Response Screen",
        manual_parameters=[
            openapi.Parameter('itemType', openapi.IN_QUERY, description="Item Type", type=openapi.TYPE_INTEGER),
            openapi.Parameter('plant', openapi.IN_QUERY, description="Plant", type=openapi.TYPE_INTEGER),
            openapi.Parameter('dept', openapi.IN_QUERY, description="Department", type=openapi.TYPE_INTEGER),
            openapi.Parameter('ccrGp', openapi.IN_QUERY, description="CCR Group", type=openapi.TYPE_INTEGER),
            openapi.Parameter('ccr', openapi.IN_QUERY, description="CCR", type=openapi.TYPE_INTEGER)
        ],
         responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No data Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )

    def get(self, request):
        try:
            logger.info("Enquiry Response View Porcessing started")
            #Read filter parameters
            param_item_type = request.GET.get('itemType')
            param_ccr = request.GET.get('ccr')
            param_ccr_group = request.GET.get('ccrGp')
            param_plant = request.GET.get('plant')
            param_dept = request.GET.get('dept')

            # Fetch ccr master data , ccr group name, plant name and dept name
            ccr_data =  CCRMaster.objects.filter(plant__is_valid = True).all().prefetch_related('ccr_group').prefetch_related('plant').prefetch_related('dept').values('ccr_id','ccr_code','ccr_name','ccr_group_id','ccr_group__ccr_group_name','plant_id','dept_id','plant__plant_name','dept__dept_name')
            logger.info("Fetched CCR master data")

            #Prepare a querylist for applying filter
            queryList  = []
            if param_ccr is not None:
                queryList.append(Q(ccr_id = param_ccr))
            if param_ccr_group is not None:
                queryList.append(Q(ccr_group_id = param_ccr_group))
            if param_plant is not None:
                queryList.append(Q(plant_id = param_plant))
            if param_dept is not None:
                queryList.append(Q(dept_id = param_dept))

            if len(queryList) > 0:
                combined_qer = reduce(and_, queryList)
                ccr_data = ccr_data.filter(combined_qer)
            logger.info("Query list formed based on parameters")

            #Get ccr ids into ccr_id_list
            ccr_id_list = [ccr['ccr_id'] for ccr in ccr_data]
            logger.info("CCR id list created")

            # Fetch Item Type (Product Group) for all CCRs
            ccr_item_types = CCRItemTypeMapping.objects.filter(ccr_id__in=ccr_id_list).prefetch_related('item_type').values('ccr_id','item_type__item_type_id','item_type__item_type')
            logger.info("Fetched Item Types for all CCRs")

            # Get ccr_item_types based on applied filter
            if param_item_type is not None:
                ccr_item_types = ccr_item_types.filter(item_type__item_type_id__in = param_item_type)
            logger.info("Item type filter applied on ccr_item_types collection")

            #Get ccr ids into ccr_id_list
            ccr_id_list = [ccr['ccr_id'] for ccr in ccr_item_types]
            logger.info("CCR id list created")

            #Get CCRData based on ItemType filter
            ccr_data = ccr_data.filter(ccr_id__in=ccr_id_list)
            logger.info("ccr data filtered based on item type parameter")

            #Prepare Item type id list to get corresponding buffers
            item_type_id_list = [item['item_type__item_type_id'] for item in ccr_item_types]
            logger.info("Item type filter applied on ccr_item_types collection")

            # Fetch Item Type (Product Group) and buffer mapping data
            item_types_buffer = BufferItemTypeMapping.objects.filter(item_type__in=item_type_id_list).prefetch_related('buffer').prefetch_related('buffer__buffer_type').values('item_type','buffer__buffer_size','buffer__buffer_type__buffer_type')
            buffer_item_type_map = {}
            for item in item_type_id_list:
                if item not in buffer_item_type_map:
                    buffer_item_type_map[item] = { 'id' : item,
                                                   'proc_size' : 0,
                                                   'prod_size' : 0,
                                                }

            for itemType in item_types_buffer:
                buffer_type = itemType['buffer__buffer_type__buffer_type'].lower()
                if 'prod' in buffer_type:
                    buffer_item_type_map[itemType['item_type']]['prod_size'] =itemType['buffer__buffer_size']
                elif 'proc' in buffer_type:
                    buffer_item_type_map[itemType['item_type']]['proc_size'] =itemType['buffer__buffer_size']

            logger.info("Fetched Item Types- Buffer mapping data")

            # create ccr-item_type-buffer mapping
            ccr_item_type_buffer_map = {}
            for data in ccr_item_types:
                if data['ccr_id'] not in ccr_item_type_buffer_map:
                    ccr_item_type_buffer_map[data['ccr_id']] = {}
                ccr_item_type_buffer_map[data['ccr_id']][data['item_type__item_type']] = buffer_item_type_map[data['item_type__item_type_id']]
            logger.info("Created CCR_ItemType_Buffer mapping")

            # Fetch FOL data for all CCRs
            fol_data = FOL_Data.objects.filter(ccr_id__in=ccr_id_list).values('ccr_id','fol_in_days')
            ccr_fol_map = {fol['ccr_id']: fol['fol_in_days'] for fol in fol_data}
            logger.info("Fetched fol data for all CCRs")

            #create response data
            response_data = []
            for ccr in ccr_data:
                ccr_name = ccr['ccr_name']
                ccr_group_name = ccr['ccr_group__ccr_group_name']
                plant_name = ccr['plant__plant_name']
                dept_name = ccr['dept__dept_name']
                fol = ccr_fol_map.get(ccr['ccr_id'])
                item_types = ccr_item_type_buffer_map.get(ccr['ccr_id'])

                data = {
                    'cid' : ccr['ccr_id'],
                    'plid' : ccr['plant_id'],
                    'plnm' : plant_name,
                    'dpid' : ccr['dept_id'],
                    'dpnm' : dept_name,
                    'gid' : ccr['ccr_group_id'],
                    'gnm' : ccr_group_name,
                    'cnm' : ccr_name,
                    'fol' : fol,
                    'it' : item_types
                }
                response_data.append(data)
            logger.info("Response data created")

            # sort response data if it has more than 1 record
            if len(response_data) > 1:
                response_data = sorted(response_data, key=lambda x: (x['fol'] is not None, x['fol']), reverse=True)
                logger.info("Response data arranged in descending order based on FOL")
                
            logger.info("Returning the paginated response for Enquiry response view")
            return api_response(response_data, msg="Enquiry response data fetched successfully", status_code=status.HTTP_200_OK)

        except Exception as ex:
            logger.error(f"Exception occurred in Enquiry Response View: {str(ex)}")
            return api_response(error=f"Object does not exist: {str(ex)}", status_code=status.HTTP_400_BAD_REQUEST)

# Get BM Trend API
class BMTrendDataView(APIView):
    @swagger_auto_schema(
        operation_description="Fetch color trend data for the past 90 days with an optional plant filter",
        manual_parameters=[
            openapi.Parameter(
                'plantId', openapi.IN_QUERY,description="Filter results by plant ID", type=openapi.TYPE_INTEGER, required=False
            )
        ],
        responses={
            200: openapi.Response(description="Successful response"),
            400: openapi.Response(description="Bad Request"),
        }
    )
    def get(self,request):
        default_horizon = 90
        try:
            plant_id_param = request.GET.get('plantId')
            if plant_id_param is not None:
                filter_condition = {'plant': plant_id_param}
            else:
                filter_condition = {}

            ninety_days_back_date = date.today() - timedelta(days = default_horizon)
            distinct_orders = OrderHistory.objects.filter(**filter_condition, run_date__gte = ninety_days_back_date).values('order_id','line_id','color','run_date','plant','plant__plant_name').distinct().order_by('run_date')
            logger.info('Distinct orders have been fetched for previous 90 days from orderhistory')
            #fetch all plant data from PlantMaster
            plant_master_data = PlantMaster.objects.values('plant_id','plant_name')
            logger.info('Plant master data fetched')
            orders = distinct_orders.values('run_date','color').annotate(color_count = Count('color')).order_by('run_date','color')
            logger.info('Color count for a specific run date')
            result = {}
            color_map = color_mapping()
            for order in orders:
                run_date = order['run_date']
                run_date = run_date.isoformat()
                color = order['color']
                color = color.capitalize()
                color_initials = color_map.get(color)
                colorcount = order['color_count']
                if run_date not in result:
                    result[run_date] = {}
                result[run_date][color_initials] = colorcount

            result["plants"] = {plant["plant_id"]: plant["plant_name"] for plant in plant_master_data}
           
            return api_response(data = result,msg='Data fetched successfully',status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.info(f'An Exception has occurred in the BM Trend Data because of {str(e)}')
            return api_response(msg=f'An Exception has occurred in the BM Trend Data because of {str(e)}',status_code=status.HTTP_400_BAD_REQUEST)

class GetOrdersForDDQView(APIView):
    pagination = CustomPagination
    @swagger_auto_schema(
        operation_description='DDQ - Get order data for scheduled and unscheduled orders',
        manual_parameters=[
            openapi.Parameter('unSch',openapi.IN_QUERY,type=openapi.TYPE_INTEGER,description='parameter for scheduled or unscheduled'),
            openapi.Parameter('export', openapi.IN_QUERY, type=openapi.TYPE_INTEGER, description='Excel export parameters'), 
            openapi.Parameter('report_name', openapi.IN_QUERY, type=openapi.TYPE_STRING, description='report name parameter'),
            openapi.Parameter('analytics', openapi.IN_QUERY, type=openapi.TYPE_INTEGER, description='parameter for analytics'),
        ],
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No data Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )
    def get(self,request):
        return self.getOrderForDDQ(request)
    
    def put(self,request):
        return self.getOrderForDDQ(request,method = 'PUT')

    def getAnalyticsData(self,request):
        try:
            MTO_Orders = 'MTO'
            prod = 'prod'
            proc = 'proc'
            order_data = OrderData.objects.filter(vf_order_type = MTO_Orders).values('order_key','due_date','route__route_id')
            logger.info("Order data has been fetched successfully")

            unscheduled_orders = order_data.filter(due_date__isnull = True)
            total_unassigned_routes = len(unscheduled_orders.filter(route__route_id__isnull = True))
            total_scheduled_orders = len(order_data) - len(unscheduled_orders)
            order_keys = [order['order_key'] for order in unscheduled_orders]
            order_buffer_data = OrderBufferMapping.objects.filter(order__in=order_keys).values(
            'order', 'buffer', 'buffer__buffer_size', 'buffer__buffer_type__buffer_type', 'buffer__buffer_code')
            logger.info("Order buffer data has been fetched successfully")
            
            total_assigned_prod_buffer = len(order_buffer_data.filter(buffer__buffer_type__buffer_type__icontains = prod).distinct())
            total_assigned_proc_buffer = len(order_buffer_data.filter(buffer__buffer_type__buffer_type__icontains = proc).distinct())
            total_unassigned_prod_buffer = len(unscheduled_orders) - total_assigned_prod_buffer
            total_unassigned_proc_buffer = len(unscheduled_orders) - total_assigned_proc_buffer
            total_unscheduled_orders = max(total_unassigned_prod_buffer , total_unassigned_routes , len(unscheduled_orders))

            total_orders = len(order_data)
            logger.info("Total order count has been calculated successfully")

            data = {
                'pcb' : total_unassigned_proc_buffer,
                'pdb' : total_unassigned_prod_buffer,
                'ccr' : total_unassigned_routes,
                'us' : total_unscheduled_orders,
                'sc' : total_scheduled_orders,
                'ttl' : total_orders
            }
            logger.info("Data for the analytics generated")

            return api_response(data = data , msg="Analytics data has been fetched successfully",status_code = status.HTTP_200_OK)
        except Exception as e:
            return api_response(msg=f"An exception has occurred while fetching analytics data due to {str(e)}",status_code = status.HTTP_400_BAD_REQUEST)


    def getOrderForDDQ(self, request,method = 'GET'):
        try:
            headers = None
            if method == 'PUT':
                data = request.data
                headers = data.get('headers',{}) if data else None
            else:
                data = None 

            analytics = request.GET.get('analytics')
            analytics_params = bool(int(analytics)) if analytics else False
            if analytics_params:
                return self.getAnalyticsData(request)
            export = request.GET.get('export')
            export_param = bool(int(export)) if export else None

            isBomExplosion_param = request.GET.get('isBomExplosion')
            isBomExplosion = bool(int(isBomExplosion_param)) if isBomExplosion_param else False

            report_name = request.GET.get('report_name')

            filter_applied = False
            filter_data = request.data
            isFetchOnlyUnScheduledOrders = request.GET.get('unSch')
            isFetchOnlyUnScheduledOrders = bool(int(isFetchOnlyUnScheduledOrders)) if isFetchOnlyUnScheduledOrders is not None else False
            if isFetchOnlyUnScheduledOrders:
                filter_condition = {'due_date__isnull': True}
            else:
                filter_condition = {}
            product_permissions,location_permissions,is_admin = GetUserDetails(filter_data)
            logger.info('Permission data is fetched from the payload')

            orders_for_scheduling = OrderData.objects.filter(**filter_condition, vf_order_type = 'MTO').values(
                'order_id', 'line_id', 'order_key', 'item__attributes', 'item__item_code',
                'item__item_description', 'item__item_type__item_type','item__item_type__item_type_id', 'total_qty',
                'pending_qty', 'pending_ccr_qty', 'plant__plant_id', 'plant__plant_name',
                'dept__dept_id', 'dept__dept_name', 'customer__cust_code',
                'customer__attribute', 'customer__cust_name', 'market_based_order_type',
                'route__route_code', 'route__route_id', 'route__route_name', 'expected_due_date',
                'order_value', 'ccr__ccr_id', 'ccr__ccr_code', 'ccr__ccr_name', 'ccr__capacity_per_day',
                'computed_dd','order_attributes','line_order_attributes','vf_order_type','due_date'
            ).annotate(
                    in_batchwise_allocation=Exists(
                        BatchwiseComponentAllocation.objects.filter(
                            order_id=OuterRef('order_id'),
                            line_item=OuterRef('line_id')
                        )
                    )
                ).order_by('-in_batchwise_allocation', 'expected_due_date', 'order_id').distinct()
            logger.info('Fetched the orders for scheduling')
            
            orders_for_scheduling = DataPermissionFilterForOrderData(orders_for_scheduling,product_permissions,location_permissions,is_admin)
            logger.info('Filtered the order data based on the permissions of the user')

            orders_for_scheduling = filter_order_data_by_params(orders_for_scheduling, filter_data)
            order_keys = [order['order_key'] for order in orders_for_scheduling]
            buffer_data = OrderBufferMapping.objects.filter(order__in=order_keys).values(
                'order', 'buffer', 'buffer__buffer_size', 'buffer__buffer_type__buffer_type', 'buffer__buffer_code')
            logger.info('Fetched buffer data for the orders')
            
            if filter_data:
                buffer_data ,buffer_data_applied= filter_buffer_data_by_params(buffer_data,filter_data)
                filter_applied = filter_applied or buffer_data_applied
            
            buffer_code_order_mapping = {(order['order'], (order['buffer__buffer_type__buffer_type']).lower()): order['buffer__buffer_code'] for order in buffer_data}
            
            order_buffer_map = {}
            order_buffer_size_map = {}
            for data in buffer_data:
                if data['order'] not in order_buffer_map:
                    order_buffer_map[data['order']] = {}
                buffer_type = data['buffer__buffer_type__buffer_type'].lower()
                order_buffer_map[data['order']][buffer_type] = data['buffer']
                if data['order'] not in order_buffer_size_map:
                    order_buffer_size_map[data['order']] = {}
                buffer_type = data['buffer__buffer_type__buffer_type'].lower()
                order_buffer_size_map[data['order']][buffer_type] = data['buffer__buffer_size']

            item_attribute_map = {}
            customer_attribute_map = {}
            for order in orders_for_scheduling:
                if order['item__item_code'] not in item_attribute_map:
                    item_attribute_map[order['item__item_code']] = order['item__attributes']
                if order['customer__cust_code'] not in customer_attribute_map:
                    item_attribute_map[order['customer__cust_code']] = order['customer__attribute']

            logger.info('Fetched the Item and Customer attributes for the order to be scheduled')
            
            if filter_applied:
                orders_for_scheduling = orders_for_scheduling.filter(order_key__in = [data['order_key'] for data in buffer_data])

            data = []
            for order in orders_for_scheduling:
                buffer_info = order_buffer_map.get(order['order_key'], {})
                buffer_prod_code = buffer_code_order_mapping.get((order['order_key'], 'prod'), None)
                buffer_proc_code = buffer_code_order_mapping.get((order['order_key'], 'proc'), None)
                buffer_size_info = order_buffer_size_map.get(order['order_key'], {})
                combined_data = {
                    'oid': order['order_id'],
                    'ok': order['order_key'],
                    'lid': order['line_id'],
                    'did' : order['dept__dept_id'],
                    'dd' : order['due_date'],
                    'ides' : order['item__item_description'],
                    'itemt': order['item__item_type__item_type'],
                    'itid' : order['item__item_type__item_type_id'],
                    'mbot': order['market_based_order_type'],
                    'cedd': order['expected_due_date'],
                    'cdd': order['computed_dd'],
                    'in': order['item__item_code'],
                    'oq': order['total_qty'],
                    'pqty' : order['pending_qty'],
                    'pcqty' : order['pending_ccr_qty'],
                    'dn': order['dept__dept_name'],
                    'pn': order['plant__plant_name'],
                    'cn': order['customer__cust_name'],
                    'prid': buffer_info.get('prod', None),
                    'pcid': buffer_info.get('proc', None),
                    'prSz': buffer_size_info.get('prod', None),
                    'pcSz': buffer_size_info.get('proc', None),
                    'prodc': buffer_prod_code,
                    'procc': buffer_proc_code,
                    'rid': order['route__route_id'],
                    'rn': order['route__route_name'],
                    'plid': order['plant__plant_id'],
                    'ot' : order['vf_order_type'],
                    'childs': []
                }
                line_attributes = order['line_order_attributes']
                if line_attributes:
                    combined_data.update(line_attributes)
                order_attributes = order['order_attributes']
                if order_attributes:
                    combined_data.update(order_attributes)
                data.append(combined_data)
            logger.info('Response data created')
            # if filter_data is not None :
            #     data = filter_attribute_data_by_params(data, filter_data)
            if export_param:
                order_ids = []
                line_ids = []
                if isBomExplosion:
                    for item in data:
                        order_id = item.get('oid')
                        line_id = item.get('lid')
                        order_ids.append(order_id)
                        line_ids.append(line_id)
                        # if not order_id or not line_id:
                    bom_explosion_view = BomLevelExplosionForExcelExportView()
                    bom_query_dict  = request
                    bom_query_dict.data['oids'] = order_ids
                    bom_query_dict.data['lids'] = line_ids
                    bom_reponse = bom_explosion_view.post(request=bom_query_dict)
                    if bom_reponse.status_code == status.HTTP_200_OK:
                        bom_explosion_data = bom_reponse.data.get('data',{})
                    else:
                        bom_explosion_data = {}
                    if bom_explosion_data :
                        for item in data:
                            rm_key = (item.get('oid'),item.get('lid'))
                            item['bomexplosion'] = bom_explosion_data.get(rm_key,[])
                return CustomExcelExport(
                    data,
                    report_name,
                    headers,
                    isGrouped=True,
                    isChildren=isBomExplosion,
                    child_element=eChildName.bomexplosion.value,
                    name_of_report_parent=eReportName.DDQ.value,
                    name_of_report_child=eReportName.bom_explosion.value
                )
            paginator = CustomPagination()
            paginated_response_data = paginator.paginate_queryset(data, request)

            return paginator.get_paginated_response(paginated_response_data, msg="Order data for DDQ fetched successfully", status_code=status.HTTP_200_OK)
        except Exception as ex:
            logger.error(f"Exception occurred while getting orders for scheduling: {str(ex)}")
            return api_response(error=f"Object does not exist: {str(ex)}", status_code=status.HTTP_400_BAD_REQUEST)


class GetBOMLevelWiseAllocationDataView(APIView):
    @swagger_auto_schema(
    operation_description='DDQ - Get level wise Data for production batchwise component allocation',
    manual_parameters=[
            openapi.Parameter('oid',openapi.IN_QUERY,type=openapi.TYPE_STRING,description='order id',required=True),
            openapi.Parameter('lid',openapi.IN_QUERY,type=openapi.TYPE_STRING,description='line id',required=True),
        ],
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No data Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )

    def add_child_to_parent(self, parent_list, parent_code, child_data):
        for item in parent_list:
            if item['rmc'] == parent_code:
                item['child'].append(child_data)
                return True
            if self.add_child_to_parent(item['child'], parent_code, child_data):
                return True
        return False

    def get(self,request):
        try:
            order_id = request.GET.get('oid')
            line_id = request.GET.get('lid')
            if not order_id and not line_id:
                return api_response(msg='The order id and line id cannot be null')
            level_wise_component_allocation = BatchwiseProductionComponentAllocation.objects.filter(order_id = order_id,line_item = line_id).values(
                    'srl_no', 'order_id', 'line_item', 'item_code', 'plant_code', 'parent_code', 'bom_level',
                    'order_qty', 'stock_on_hand', 'stock_in_qc', 'stock_in_transit', 'order_remaining',
                    'identifier', 'simulated_qty', 'open_po', 'item_srl_no'
                )
            logger.info('component allocations for the orders has been fetched')

            item_descriptions = {order['item_code'] : order['item_description'] for order in ItemMaster.objects.filter(item_code__in = [order['item_code'] for order in level_wise_component_allocation]).values()}
    


            rm_allocated = {}
            for order in level_wise_component_allocation:
                    rm_key = (order['order_id'], order['line_item'])
                    if rm_key not in rm_allocated:
                        rm_allocated[rm_key] = {}
                    key = (order['order_id'], order['line_item'], order['item_code'])
                    if key not in rm_allocated[rm_key] and order['bom_level'] == 1:
                        rm_allocated[rm_key][key] = {}
                    if order['bom_level'] == 1:
                        rm_allocated[rm_key][key] = {
                            'rmc': order['item_code'],
                            'id' : item_descriptions.get(order['item_code']),
                            'bl' : order['bom_level'] - 1, 
                            'qty': order['order_qty'],
                            'soh': order['stock_on_hand'],
                            'wip': order['stock_in_qc'] + order['stock_in_transit'],
                            'gap': order['order_qty'] - (order['stock_on_hand'] + order['stock_in_qc'] + order['stock_in_transit']),
                            'child': []
                        }
                    else:
                        parent_found = False
                        # Check top level
                        for parent_item_key, parent_item_data in rm_allocated[rm_key].items():
                            if parent_item_key[2] == order['parent_code']:
                                if 'child' not in parent_item_data:
                                    parent_item_data['child'] = []
                                parent_item_data['child'].append({
                                    'rmc': order['item_code'],
                                    'id' : item_descriptions.get(order['item_code']),
                                    'bl' : order['bom_level'] - 1, 
                                    'qty': order['order_qty'],
                                    'soh': order['stock_on_hand'],
                                    'wip': order['stock_in_qc'] + order['stock_in_transit'],
                                    'gap': order['order_qty'] - (order['stock_on_hand'] + order['stock_in_qc'] + order['stock_in_transit']),
                                    'child': []
                                })
                                parent_found = True
                                break

                        # Handle nested children if parent not found at the top level
                        if not parent_found:
                            for parent_item_key, parent_item_data in rm_allocated[rm_key].items():
                                if self.add_child_to_parent(parent_item_data['child'], order['parent_code'], {
                                    'rmc': order['item_code'],
                                    'id' : item_descriptions.get(order['item_code']),
                                    'bl' : order['bom_level'] - 1, 
                                    'qty': order['order_qty'],
                                    'soh': order['stock_on_hand'],
                                    'wip': order['stock_in_qc'] + order['stock_in_transit'],
                                    'gap': order['order_qty'] - (order['stock_on_hand'] + order['stock_in_qc'] + order['stock_in_transit']),
                                    'child': []
                                }):
                                    parent_found = True
                                    break
                    
            data = []
            rm_key = (order_id,line_id)
            rm_data = rm_allocated.get(rm_key)
            for key,value in rm_data.items():
                data.append(value)
            return api_response(data=data,msg='data has been fetched successfully',status_code=status.HTTP_200_OK)
        except Exception as ex:
            logger.error(f'There has been exception in fetching the level wise data due to {str(ex)}')
            return api_response(msg=f'There has been exception in fetching the level wise data due to {str(ex)}',status_code=status.HTTP_400_BAD_REQUEST)


class DDQBufferAndRouteAssignment(APIView):#DDQ buffer route CCR Load and Estimated DD updation in DB
    @swagger_auto_schema(
        operation_description='Assignment of buffer , route  and Estimated DD',
        request_body=openapi.Schema(
            type=openapi.TYPE_OBJECT,
            properties={
                'bufferData' : openapi.Schema(
                    type=openapi.TYPE_OBJECT
                ),
                'routeData' : openapi.Schema(
                    type=openapi.TYPE_OBJECT
                )
            },
        ),
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No data Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )
    def put(self,request):
        try:
            buffer_data = request.data.get('bufferData')
            route_data = request.data.get('routeData')
            if not buffer_data and not route_data:
                return api_response(msg='Both route and buffer data cannot be empty',status_code=status.HTTP_400_BAD_REQUEST)
            
            with transaction.atomic():
                assign_buffer_view = AssignBufferAndEstimatedDueDateView()
                buffer_request = request
                buffer_request.data['ordData'] = buffer_data['ordData']
                buffer_response = assign_buffer_view.put(request = buffer_request)
                if buffer_response.status_code != status.HTTP_200_OK:
                        raise Exception("Buffer assignment failed")

                assign_route_view = AssignRouteView()
                route_request = request
                route_request.data['routeData'] = route_data
                route_response = assign_route_view.put(request=route_request)
                if route_response.status_code != status.HTTP_200_OK:
                    raise Exception("Route assignment failed")


            return api_response(msg='Buffer and route assigned successfully', status_code=status.HTTP_200_OK)

        except Exception as e:
            logger.error(f'Exception has occurred in the DDQBRCEAssignment due to {str(e)}')
            return api_response(msg=f'Exception has occurred in the DDQBRCEAssignment view due to {str(e)}', status_code=status.HTTP_500_INTERNAL_SERVER_ERROR)


class AssignBufferAndEstimatedDueDateView(APIView):
    @swagger_auto_schema(
    operation_description="DDQ - Assign buffer and Estimated Due Date to orders",
    request_body=openapi.Schema(
        type=openapi.TYPE_OBJECT,
        properties={
            'ordData': openapi.Schema(
                type=openapi.TYPE_ARRAY,
                items=openapi.Schema(
                    type=openapi.TYPE_OBJECT,
                    properties={
                        'ok': openapi.Schema(type=openapi.TYPE_STRING, description='Order Key'),
                        'prod_id': openapi.Schema(type=openapi.TYPE_INTEGER, description='production buffer id'),
                        'proc_id': openapi.Schema(type=openapi.TYPE_INTEGER, description='procurement buffer id'),
                        'ccr' : openapi.Schema(type=openapi.TYPE_INTEGER,description='max fol ccr'),
                        'estdd' : openapi.Schema(type=openapi.TYPE_STRING,description='estimated due date',format='date')
                    },
                    required=['ok']
                        )
                    )
                },
                required=['ordData']
            )
        )
    def put(self, request):
        try:
            order_data = request.data.get('ordData')
            if not order_data:
                return api_response(msg= 'The order data for buffer assignment must not be empty', status_code=status.HTTP_400_BAD_REQUEST)

            order_keys = [data['ok'] for data in order_data]
            ccrs = [data['ccr'] for data in order_data]
            orders = OrderData.objects.filter(order_key__in=order_keys)
            logger.info('orders from OrderData table fetched for buffer assignment')
            orders_dict = {order.order_key: order for order in orders}
            logger.info('order key and order data dictionary formed')

            ccr_instances = CCRMaster.objects.filter(ccr_id__in = ccrs)
            ccr_instance_map = {ccr.ccr_id : ccr for ccr in ccr_instances}
            buffer_order_mapping = OrderBufferMapping.objects.filter(order__in=orders).select_related('buffer')
            logger.info('Order buffer mapping data fetched')
            buffer_order_mapping_dict = {(mapping.order.order_key, mapping.buffer.buffer_type.buffer_type_id): mapping for mapping in buffer_order_mapping}

            buffer_ids = set()
            for data in order_data:
                if 'prod_id' in data:
                    buffer_ids.add(data['prod_id'])
                if 'proc_id' in data:
                    buffer_ids.add(data['proc_id'])


            buffer_buffer_type = BufferMaster.objects.filter(buffer_id__in=buffer_ids).select_related('buffer_type')
            logger.info('Fetched buffer type data from buffer master')
            buffers_dict = {buffer.buffer_id: buffer for buffer in buffer_buffer_type}

            order_buffer_mapping_to_update = []
            order_buffer_mapping_to_create = []
            order_data_to_be_updated =[]
            for data in order_data:
                order_key = data['ok']
                prod_id = data.get('prod_id')
                proc_id = data.get('proc_id')

                order = orders_dict.get(order_key)
                if not order:
                    logger.error(f'Order with key {order_key} does not exist.')
                    continue

                estimated_dd = data['estdd']
                ccr = data['ccr']
                if estimated_dd:
                    order_instance = orders_dict.get(order_key,{})
                    ccr_instance = ccr_instance_map.get(ccr,None) if ccr else None
                    if order_instance:
                        order_instance.computed_dd = estimated_dd
                        order_instance.ccr = ccr_instance
                        order_data_to_be_updated.append(order_instance)

                if prod_id:
                    buffer = buffers_dict.get(prod_id)
                    if buffer and  ('prod' in buffer.buffer_type.buffer_type.lower()):
                        mapping_key = (order_key, buffer.buffer_type.buffer_type_id)
                        if mapping_key in buffer_order_mapping_dict:
                            buffer_order_mapping_dict[mapping_key].buffer = buffer
                            order_buffer_mapping_to_update.append(buffer_order_mapping_dict[mapping_key])
                        else:
                            order_buffer_mapping_to_create.append(OrderBufferMapping(order=order, buffer=buffer))

                if proc_id:
                    buffer = buffers_dict.get(proc_id)
                    if buffer and ('proc' in buffer.buffer_type.buffer_type.lower()) :
                        mapping_key = (order_key, buffer.buffer_type.buffer_type_id)
                        if mapping_key in buffer_order_mapping_dict:
                            buffer_order_mapping_dict[mapping_key].buffer = buffer
                            order_buffer_mapping_to_update.append(buffer_order_mapping_dict[mapping_key])
                        else:
                            order_buffer_mapping_to_create.append(OrderBufferMapping(order=order, buffer=buffer))
                
            
            logger.info('Data arranged for updation and creation')
            with transaction.atomic():
                if order_buffer_mapping_to_update:
                    OrderBufferMapping.objects.bulk_update(order_buffer_mapping_to_update, ['buffer'])
                if order_buffer_mapping_to_create:
                    OrderBufferMapping.objects.bulk_create(order_buffer_mapping_to_create)
                if order_data_to_be_updated:
                    OrderData.objects.bulk_update(order_data_to_be_updated,["computed_dd","ccr"])

            return api_response(msg='Buffer for selected orders updated successfully', status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f'Exception has occurred due to {str(e)}')
            return api_response(msg=f'The exception has occurred in the assign buffer view due to {str(e)}', status_code=status.HTTP_500_INTERNAL_SERVER_ERROR)

class AssignRouteView(APIView):
    @swagger_auto_schema(
        operation_description="route assignment",
        manual_parameters=[
            openapi.Parameter('update_order_wip', openapi.IN_QUERY, type=openapi.TYPE_INTEGER, description='parameter to check that the request is from DDQ or from Full kit and dynamic Release'),
        ],
        request_body=openapi.Schema(
            type=openapi.TYPE_OBJECT,
            properties={
                'routeData': openapi.Schema(
                    type=openapi.TYPE_OBJECT,
                    properties={
                        'orders': openapi.Schema(
                            type=openapi.TYPE_ARRAY,
                            items=openapi.Schema(
                                type=openapi.TYPE_OBJECT,
                                properties={
                                    'route': openapi.Schema(type=openapi.TYPE_STRING, description='Route value'),
                                    'ok' : openapi.Schema(type=openapi.TYPE_STRING,description='order id'),
                                    'ccrdetails': openapi.Schema(
                                        type=openapi.TYPE_ARRAY,
                                        items=openapi.Schema(
                                            type=openapi.TYPE_OBJECT,
                                            properties={
                                                'ccrid': openapi.Schema(type=openapi.TYPE_INTEGER, description='ccr id'),
                                                'ccrgrp' : openapi.Schema(type=openapi.TYPE_INTEGER,description='ccr group'),
                                                'pcQty' : openapi.Schema(type=openapi.TYPE_INTEGER,description='pending ccr quanitiy'),
                                                'pos' : openapi.Schema(type=openapi.TYPE_STRING,description='position of ccr'),
                                                'ol': openapi.Schema(type=openapi.TYPE_STRING, description='Order load'),
                                            },
                                        ),
                                        description='List of order details'
                                    ),
                                },
                            ),
                        ),
                    },
                    required=['orders']
                ),
            },
            required=['routeData']
        )
    )
    def put(self, request):
        try:
            route_orders = request.data.get('routeData')
            order_data = route_orders['orders']
            order_keys = [order['ok'] for order in order_data]
            ccr_id_set = set()
            ccrgrp_set = set()
            Update_Order_Wip = request.GET.get('update_order_wip')
            Update_Order_Wip_params = bool(int(Update_Order_Wip)) if Update_Order_Wip else False 
            for data in order_data:
                ccr_data = data['ccrdetails']
                for details in ccr_data:
                    if details['ccrid'] not in ccr_id_set:
                        ccr_id_set.add(details['ccrid'])
                    if details['ccrgrp'] not in ccrgrp_set:
                        ccrgrp_set.add(details['ccrgrp'])

            ccr_ids = list(ccr_id_set)
            ccr_grps = list(ccrgrp_set)

            if not order_keys:
                return api_response({'msg': 'There should be at least one order to assign the route'}, status_code=status.HTTP_400_BAD_REQUEST)

            # Fetch OrderData instances using order_keys
            order_instances = OrderData.objects.filter(order_key__in=order_keys)
            logger.info('Fetched the order data instances')
            order_instance_dict = {order.order_key: order for order in order_instances}

            ccr_instances = {ccr.ccr_id: ccr for ccr in CCRMaster.objects.filter(ccr_id__in=ccr_ids)}
            logger.info('Fetched the ccr instances')
            
            ccr_group_instances = CCRGroupMaster.objects.filter(ccr_group_id__in = ccr_grps)
            ccr_group_instance_dict = {data.ccr_group_id : data for data in ccr_group_instances}
            logger.info('Fetched the ccr group instances')
            
            with transaction.atomic():
                orders_to_be_updated = []
                new_route_details = []
                new_ccr_details_records = []
                for order in order_data:
                    route_name = order['route']
                    route_master_instance, route_master_created = RouteMaster.objects.get_or_create(
                        route_name=route_name,
                        defaults={'route_code': f'r_{RouteMaster.objects.count() + 1}'}
                    )
                    logger.info('Route data fetched if it exists otherwise created a new route in Route Master')

                    order_instance = order_instance_dict.get(order['ok'],{})
                    if order_instance:
                        order_instance.route = route_master_instance
                    orders_to_be_updated.append(order_instance)
                    
                    if route_master_created:
                        for data in order['ccrdetails']:
                            ccr_group = data['ccrgrp']
                            group_instance = ccr_group_instance_dict.get(ccr_group)
                            new_route_details.append(
                                RouteDetails(
                                    route = route_master_instance,
                                    ccr = ccr_instances.get(data['ccrid'],None),
                                    ccr_grp = group_instance,
                                    position = data['pos']
                                )
                            )

                    LineCCRDetails.objects.filter(order = order_instance).delete()
                    order_ccr_detail = order['ccrdetails']
                    for ccr in order_ccr_detail:
                        new_ccr_details_records.append(
                                LineCCRDetails(
                                    order = order_instance,
                                    route = route_master_instance,
                                    ccr = ccr_instances.get(ccr['ccrid']),
                                    pending_ccr_qty = ccr['pcQty'],
                                    order_load = ccr['ol']
                                )
                        )
                
                if orders_to_be_updated:
                    OrderData.objects.bulk_update(orders_to_be_updated, ['route'])
                
                if new_route_details:
                    RouteDetails.objects.bulk_create(new_route_details)

                if new_ccr_details_records:
                    LineCCRDetails.objects.bulk_create(new_ccr_details_records)
                
                if Update_Order_Wip_params:
                    update_order_wip_data_view = UpdateOrderWIPDataView()
                    update_order_wip_data_request = request
                    update_order_wip_data_request.data['order_keys'] = order_keys
                    update_order_wip_data_response = update_order_wip_data_view.put(request=update_order_wip_data_request)
                    if update_order_wip_data_response.status_code != status.HTTP_200_OK:
                        raise Exception("Order WIP Data updation failed") 

                    save_fol_data_view = SaveFolGapAndUpdateFolDataView()
                    save_fol_data_request = request
                    save_fol_data_response = save_fol_data_view.put(request=save_fol_data_request)
                    if save_fol_data_response.status_code != status.HTTP_200_OK:
                        raise Exception("FOL data updation failed") 

            return api_response(msg='The Route has been assigned to the orders', status_code=status.HTTP_200_OK)

        except Exception as e:
            logger.error(f'Exception has occurred due to {str(e)}')
            return api_response({'msg': f'Exception has occurred in the assign route view due to {str(e)}'}, status_code=status.HTTP_500_INTERNAL_SERVER_ERROR)


class SaveFolGapAndUpdateFolDataView(APIView):
    @swagger_auto_schema(
        operation_description="Save FOL gap and update FOL data for an order",
        request_body=openapi.Schema(
            type=openapi.TYPE_OBJECT,
            properties={
                'routeData': openapi.Schema(
                    type=openapi.TYPE_OBJECT,
                    properties={
                        'orders': openapi.Schema(
                            type=openapi.TYPE_ARRAY,
                            items=openapi.Schema(
                                type=openapi.TYPE_OBJECT,
                                properties={
                                    'rid': openapi.Schema(type=openapi.TYPE_INTEGER, description="Route ID"),
                                    'route': openapi.Schema(type=openapi.TYPE_STRING, description="Route value"),
                                    'ok': openapi.Schema(type=openapi.TYPE_STRING, description="Order key"),
                                    'ccrdetails': openapi.Schema(
                                        type=openapi.TYPE_ARRAY,
                                        items=openapi.Schema(
                                            type=openapi.TYPE_OBJECT,
                                            properties={
                                                'ccrid': openapi.Schema(type=openapi.TYPE_INTEGER, description='CCR ID'),
                                                'ccrgrp': openapi.Schema(type=openapi.TYPE_INTEGER, description='CCR group'),
                                                'pcQty': openapi.Schema(type=openapi.TYPE_INTEGER, description='Pending CCR quantity'),
                                                'pos': openapi.Schema(type=openapi.TYPE_STRING, description='Position of CCR'),
                                                'ol': openapi.Schema(type=openapi.TYPE_NUMBER, description='Order load'),
                                            },
                                        ),
                                        description="List of CCR details"
                                    ),
                                    'ccr_fol_gap': openapi.Schema(
                                        type=openapi.TYPE_ARRAY,
                                        items=openapi.Schema(
                                            type=openapi.TYPE_OBJECT,
                                            properties={
                                                'ccrname': openapi.Schema(type=openapi.TYPE_STRING, description='CCR name'),
                                                'ccrid': openapi.Schema(type=openapi.TYPE_INTEGER, description='CCR ID'),
                                                'fol_gap': openapi.Schema(type=openapi.TYPE_NUMBER, description='FOL gap value'),
                                            },
                                        ),
                                        description="List of CCR fol gap data"
                                    ),
                                    'ccr_order_load': openapi.Schema(
                                        type=openapi.TYPE_ARRAY,
                                        items=openapi.Schema(
                                            type=openapi.TYPE_OBJECT,
                                            properties={
                                                'ccrname': openapi.Schema(type=openapi.TYPE_STRING, description='CCR name'),
                                                'ccrid': openapi.Schema(type=openapi.TYPE_INTEGER, description='CCR ID'),
                                                'order_load': openapi.Schema(type=openapi.TYPE_NUMBER, description='Order load value'),
                                            },
                                        ),
                                        description="List of CCR order load data"
                                    ),
                                },
                            ),
                        )
                    },
                    required=['orders']
                )
            },
            required=['routeData']
        ),
        responses={
            200: openapi.Response(description="FOL gap and FOL data updated successfully"),
            400: openapi.Response(description="Invalid input / Missing order details"),
            404: openapi.Response(description="Order not found"),
            500: openapi.Response(description="Server error while saving fol gap"),
        }
    )
    
    def put(self, request):
        try:
            route_orders = request.data.get('routeData')
            order_details = route_orders['orders']
            if not order_details:
                return api_response({'msg': "No order details provided"}, status_code=status.HTTP_400_BAD_REQUEST)

            order_key = order_details[0].get('ok')
            ccr_fol_gap = order_details[0].get('ccr_fol_gap',[])
            ccr_order_load= order_details[0].get('ccr_order_load',[])

            # Collect all CCR ids
            all_ccr_ids = {d.get("ccrid") for d in (ccr_fol_gap + ccr_order_load)}

            order_instance = OrderData.objects.filter(order_key=order_key).first()
            if not order_instance:
                return api_response({"msg": "Order not found"}, status_code=status.HTTP_404_NOT_FOUND)

            ccr_instances = CCRMaster.objects.in_bulk(all_ccr_ids, field_name="ccr_id")
            fol_data_dict = FOL_Data.objects.filter(ccr_id__in=all_ccr_ids).in_bulk(field_name="ccr_id")

            new_orderwise_folgap_records = []
            fol_data_to_be_updated = []

            for data in ccr_fol_gap:
                ccr_id = data.get("ccrid")
                gap = Decimal(str(data.get("fol_gap", "0")))

                OrderwiseFolGap.objects.filter(order_key=order_instance,ccr_id =ccr_id).delete()

                new_orderwise_folgap_records.append(
                    OrderwiseFolGap(
                        order_key=order_instance,
                        ccr=ccr_instances.get(ccr_id),
                        fol_gap=gap,
                    )
                )

                fol_instance = fol_data_dict.get(data['ccrid'])
                if fol_instance:
                    fol_instance.fol_in_days -= gap
                    fol_data_to_be_updated.append(fol_instance)
                   
            for data in ccr_order_load:
                ccr_id = data.get("ccrid")
                order_load = Decimal(str(data.get("order_load", "0")))

                fol_instance = fol_data_dict.get(data['ccrid'])
                if fol_instance:
                    fol_instance.fol_in_days += order_load
                    fol_data_to_be_updated.append(fol_instance)
            
            with transaction.atomic():
                if new_orderwise_folgap_records:
                    OrderwiseFolGap.objects.bulk_create(new_orderwise_folgap_records)
                if fol_data_to_be_updated:
                    FOL_Data.objects.bulk_update(fol_data_to_be_updated,['fol_in_days'])

            logger.info(f"Updated fol gap for order {order_key}")
            return api_response(msg='FOL gap and FOL data updated successfully', status_code=status.HTTP_200_OK)

        except Exception as e:
            logger.error(f'Exception has occurred in SaveFolGapAndUpdateFolDataView due to {str(e)}')
            return api_response({'msg': f'Exception has occurred in saving fol gap due to {str(e)}'}, status_code=status.HTTP_500_INTERNAL_SERVER_ERROR)


class AssignDueDateView(APIView):
    # is in progress
    @swagger_auto_schema(
    operation_description='DDQ - Assign Due date to the orders',
        request_body = openapi.Schema(
            type=openapi.TYPE_OBJECT,
            properties={
                'orderData': openapi.Schema(
                    type=openapi.TYPE_ARRAY,
                    items=openapi.Schema(
                        type=openapi.TYPE_OBJECT,
                        properties={
                            'ok': openapi.Schema(type=openapi.TYPE_STRING, description='order key to update due date'),
                            'dd': openapi.Schema(type=openapi.TYPE_STRING, format='date', description='due date to be assigned'),
                            'rd': openapi.Schema(type=openapi.TYPE_STRING, format='date', description='release date for order'),
                            'pobsz': openapi.Schema(type=openapi.TYPE_INTEGER, description='post order buffer size for order')
                        },
                        required=['ok', 'dd', 'rd']
                    )
                )
            }
        )

    )

    def put(self,request):
        try:
            order_data = request.data.get('orderData')
            if not order_data:
                return api_response('The orders and due date cannot be empty',status_code=status.HTTP_400_BAD_REQUEST)

            order_keys = []

            for order in order_data:
                order_keys.append(order['ok'])
            
            order_instances = OrderData.objects.filter(order_key__in = order_keys)
            order_buffer_data_instances = OrderBufferMapping.objects.filter(order__in = order_keys)
            order_buffer_map_data = {}
            for data in order_buffer_data_instances:
                if data.order not in order_buffer_map_data:
                    order_buffer_map_data[data.order] = []
                order_buffer_map_data[data.order].append(data)
            logger.info('Orders has been fetched for which due date has to be assigned')
            # Todays date for updating the scheduled on column
            todays_date = date.today()

            order_info_dict = {order['ok'] : order for order in order_data}
            orders_to_be_updated = []
            
            auto_release = DBRSettings.objects.get(flag = 'AutoRelease')

            order_buffer_map_to_be_updated = []
            for order in order_instances:
                order_key = order.order_key
                order_info = order_info_dict.get(order_key)
                post_order_buffer_size = order_info['pobsz'] if order_info['pobsz'] else None
                due_date = datetime.strptime(order_info['dd'], '%Y-%m-%d').date()
                release_date = order_info['rd']
                order_buffer_data_list = order_buffer_map_data.get(order,None)
                if order_buffer_data_list:
                    for order_buffer_data in order_buffer_data_list:
                        if 'prod' in order_buffer_data.buffer.buffer_type.buffer_type.lower():
                            order_buffer_data.buffer_date = release_date
                            order_buffer_map_to_be_updated.append(order_buffer_data)
                        if 'proc' in order_buffer_data.buffer.buffer_type.buffer_type.lower():
                            proc_buff_size = order_buffer_data.buffer.buffer_size
                            prod_buffer_size = order_buffer_data_instances.filter(order = order_key,buffer__buffer_type__buffer_type__icontains = 'prod',buffer__buffer_size__isnull = False).values('buffer__buffer_size')[0]
                            if prod_buffer_size:
                                proc_rope_date = due_date - timedelta(days = prod_buffer_size.get('buffer__buffer_size',0) - proc_buff_size)
                                order_buffer_data.buffer_date = proc_rope_date
                                order_buffer_map_to_be_updated.append(order_buffer_data)
                
                order.planned_release_date = release_date
                order.post_order_buffer_size = post_order_buffer_size
                formatted_release_date = (datetime.strptime(release_date, '%Y-%m-%d').date())
                calculated_pre_order_buffer_size = (formatted_release_date - todays_date).days
                order.pre_order_buffer_size = max(calculated_pre_order_buffer_size, 0)
                order.due_date = due_date
                order.scheduled_on = todays_date
                
                # Changes requested by Soumya as it is observed in Mallcom Shoes , future actual release date was captured
                if (int(auto_release.value) == 1 or auto_release.value == 'True') and (formatted_release_date == todays_date):
                    order.actual_released_date = date.today() 
                    order.is_rm_released = True 
                else:
                    order.actual_released_date = None
                    order.is_rm_released = False

                orders_to_be_updated.append(order)

            #Fields to be updated
            data_to_be_updated = {
                'post_order_buffer_size',
                'scheduled_on',
                'due_date',
                'is_rm_released',
                'actual_released_date',
                'planned_release_date',
                'pre_order_buffer_size',
                
            }

            logger.info('Data processed for due date updation')
            with transaction.atomic():
                if orders_to_be_updated:
                    OrderData.objects.bulk_update(orders_to_be_updated,data_to_be_updated)
                if order_buffer_map_to_be_updated:
                    OrderBufferMapping.objects.bulk_update(order_buffer_map_to_be_updated,["buffer_date"])
            return api_response(msg=f'The due date has been updated successfully',status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.info(f'An Exception has occurred in the assign due date view due to {str(e)}')
            return api_response(msg=f'An Exception has occurred in the assign due date view due to {str(e)}', status_code=status.HTTP_500_INTERNAL_SERVER_ERROR)


# ccr for buffer penetration of order will be given by UI 
class CalculateAndUpdateBufferPenetration(APIView):
    @swagger_auto_schema(
        operation_description='Assign the bpp for the orders',
        request_body=openapi.Schema(
            type=openapi.TYPE_ARRAY,
            items=openapi.Schema(
                type=openapi.TYPE_STRING
            )
        ),
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No data Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )
    def put(self,request):
        try:
            # proc rope date is not calculated in this api
            if(request.POST):
                orders_for_bpp = request.POST.get('orderData')
            else:
                orders_for_bpp = request.data.get('orderData')

            today = date.today()
            least_allowed_pen = -99999999
            threshold_black = 100
            threshold_red = 67
            threshold_yellow = 34
            threshold_green = 0
            # CCR working date data
            ccr_wise_working_dates = DailyWorkingCalendar.objects.filter(working_date__gte=today).values('lno','ccr','plant','working_date').order_by('working_date')
            logger.info('Fetched daily working data for the CCR')
        
            # Calculating next working day for each CCR
            working_date_map = {}
            for data in ccr_wise_working_dates:
                    working_key = (data['ccr'],data['plant'])
                    working_date = data['working_date']
                    if working_key not in working_date_map or working_date < working_date_map[working_key]['wd']:
                        working_date_map[working_key] = {
                            'lno' : data['lno'],
                            'wd' : working_date
                    }
            logger.info('Next working date for each ccr and plant has been fetched')

            if orders_for_bpp:
                filter_condition = {'order_key__in' : orders_for_bpp}
            else:
                filter_condition = {}
            #Fetching all the order data
            scheduled_Orders = OrderData.objects.filter(due_date__isnull = False,**filter_condition)
            logger.info('All the order data for both MTA and MTO has been fetched')
            # Fetching the MTO data from all order data
            order_data = scheduled_Orders.filter(vf_order_type = 'MTO').values('order_id','order_key','delay_days','line_id','is_rm_released','item','ccr','plant','vf_order_type','post_order_buffer_size',
            'pre_order_buffer_size','color','bpp','due_date')
            logger.info('Fetched the MTO order data only whose rm is released')
            order_keys =  [order['order_key'] for order in order_data]
            # order_ccr_plant_map = {(data['ccr'],data['plant']) : data for data in order_data}

            # Fetching order buffer data for MTO orders
            order_buffer_data = OrderBufferMapping.objects.filter(order__in = order_keys).values('order','buffer__buffer_type__buffer_type','buffer__buffer_size','buffer_date','buffer__is_blue')
            logger.info('Fetched the order buffer mapping data')

            order_buffer_map = {}
            for data in order_buffer_data:
                order_key  = data['order']
                if order_key not in order_buffer_map:
                    order_buffer_map[order_key] = {}
                if data['buffer__buffer_type__buffer_type'].lower() == 'prod':
                    order_buffer_map[order_key] = {
                        'bsize' : data['buffer__buffer_size'],
                        'bdate' : data['buffer_date'],
                        'isBlue' : data['buffer__is_blue']
                    }
            
            # mto orders that need to be updated
            mto_order_data_to_be_updated = []
            # Assigning the bpp for MTO orders
            for data in order_data:
                ccr = data['ccr']
                plant = data['plant']
                buffer_info = order_buffer_map.get(data['order_key'],{})
                isBlue = buffer_info.get('isBlue')
                if isBlue == 0:
                    buff_size = buffer_info.get('bsize',0)
                    post_order_buffer_size = data['post_order_buffer_size'] if data['post_order_buffer_size'] else 0
                    due_date = data['due_date']
                    next_working_data = working_date_map.get((ccr,plant),{})
                    ccr_working_date_qs = ccr_wise_working_dates.filter(working_date = due_date,ccr = ccr,plant = plant).values('working_date','lno')
                    lno = ccr_working_date_qs[0]['lno'] if ccr_working_date_qs else 0
                    data['bpp'] = math.ceil((100.0 * ((buff_size +post_order_buffer_size) - (lno - next_working_data.get('lno',0)) - 1)) / (buff_size + post_order_buffer_size))
                    bpp = data['bpp']
                    pre_order_buffer_size = data['pre_order_buffer_size'] if  data['pre_order_buffer_size'] else 0
                    if bpp < threshold_green and pre_order_buffer_size > 0 and date.today() <= buffer_info.get('bdate',0):
                        data['color'] = 'Blue'
                    elif bpp < threshold_green:
                        data['color'] = 'White'
                    elif bpp  >= threshold_green and bpp < threshold_yellow:
                        data['color'] = 'Green'
                    elif bpp>=threshold_yellow and bpp<threshold_red:
                        data['color'] = 'Yellow'
                    elif bpp>=threshold_red and bpp<threshold_black:
                        data['color'] = 'Red'
                    elif bpp>=threshold_black:
                        data['color'] = 'Black'
                        data['delay_days'] = (next_working_data.get('lno',0) - lno)
                else:
                    data['color'] = 'Blue'
                mto_order_data_to_be_updated.append(data)   
            logger.info('BPP and color has been assigned to the orders')

            with transaction.atomic():
                try:
                    for mto_order in mto_order_data_to_be_updated:
                        order_id = mto_order.pop('order_id', None)
                        line_id = mto_order.pop('line_id', None)
                        OrderData.objects.filter(order_id=order_id, line_id = line_id).update(**mto_order)
                    logger.info('Data successfully updated')
                except Exception as e:
                    logger.error('Error while updating the data', exc_info=True)
                    return api_response( msg=str(e),status_code=status.HTTP_500_INTERNAL_SERVER_ERROR)

            return api_response(msg='Data fetched successfully',status_code=status.HTTP_200_OK)
        except Exception as ex:
            logger.info(f'An Exception has occured in the buffer penetration assignment due to {str(ex)}')
            return api_response(msg=f'An Exception has occured in the buffer penetration assignment due to {str(ex)}',status_code=status.HTTP_500_INTERNAL_SERVER_ERROR)

class OrdersAtRiskView(APIView):
    pagination_class = CustomPagination
    @swagger_auto_schema(
        operation_description='Get Orders at Risk data',
        manual_parameters=[
            openapi.Parameter('export', openapi.IN_QUERY, type=openapi.TYPE_INTEGER, description='Excel export parameters'), 
            openapi.Parameter('report_name', openapi.IN_QUERY, type=openapi.TYPE_STRING, description='report name parameter'),
        ],
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )
    def get(self,request):
        return self.getOrderForRisk(request)
    
    def put(self,request):
        return self.getOrderForRisk(request,method = 'PUT')

    def getOrderForRisk(self,request,method = "GET"):
        try:
            filter_data = request.data
            default_no_of_reasons_to_display = 10
            export = request.GET.get('export')
            graphflag =request.GET.get('graphflag')
            graph_data_param = bool(int(graphflag)) if graphflag is not None else False
            report_name = request.GET.get('report_name')
            export_param = bool(int(export)) if export is not None else False
            headers =  filter_data.get('headers',{}) if filter_data else None

            product_permissions,location_permissions,is_admin = GetUserDetails(filter_data)
            logger.info('Permission data is fetched from the payload')
            
            # Fetch impacted orders (orders with red and black color)
            order_details = OrderData.objects.filter(color__in = ['Red','Black']).exclude(major_reason_id__isnull=True, minor_reason_id__isnull=True).values(
                'color', 'bpp', 'plant__plant_name', 'dept__dept_name', 'order_id', 'vf_order_type', 'line_id', 'item_id', 'item__item_description', 'total_qty',
                'major_reason__major_reason_desc', 'minor_reason__minor_reason_desc', 'customer__cust_code', 'customer__cust_name','dept__dept_id','order_value','ccr__ccr_id'
            ).order_by('-bpp')

            order_details = DataPermissionFilterForOrderData(order_details,product_permissions,location_permissions,is_admin)
            logger.info('Filtered the order data based on the permissions of the user')

            order_details = filter_order_data_by_params(order_details,filter_data)
            logger.info('Filtered order details fetched successfully')

            logger.info('Order details fetched successfully')
            reasons = {}
            orders_at_risk = []

            for order in order_details:
                order_key = (order['major_reason__major_reason_desc'], order['minor_reason__minor_reason_desc'])
                if order_key not in reasons:
                    reason = order['major_reason__major_reason_desc'] + " | " + order['minor_reason__minor_reason_desc']
                    reasons[order_key] = {
                        'r': reason,
                        'ro': 0,
                        'bo': 0,
                    }
                if (graph_data_param):    
                    reasons[order_key]['ro'] += 1 if order['color'].lower() == 'red' else 0
                    reasons[order_key]['bo'] +=1 if order['color'].lower() == 'black' else 0
                    logger.info('Reasosns based on plant, department and major reason fetched successfully')

                orders_at_risk.append({
                    'bpp': order['bpp'],
                    'plnt': order['plant__plant_name'],
                    'oid': order['order_id'],
                    'otyp': order['vf_order_type'],
                    'li_id': order['line_id'],
                    'itmc': order['item_id'],
                    'itmd': order['item__item_description'],
                    'oqty': order['total_qty'],
                    'mjr_r': order['major_reason__major_reason_desc'],
                    'min_r': order['minor_reason__minor_reason_desc'],
                    'cc': order['customer__cust_code'],
                    'cn': order['customer__cust_name'],
                    'cl' : order['color']
                })
                logger.info('Order at risk fetched successfully')

            if(graph_data_param):
                reasons_list = list(reasons.values())
                sorted_reasons_list = sorted(reasons_list, key=lambda x : x['ro'] + x['bo'], reverse=True)
                top_ten_reasons = []

                if len(sorted_reasons_list) <= default_no_of_reasons_to_display:
                    top_ten_reasons = sorted_reasons_list
                else :
                    top_ten_reasons = sorted_reasons_list[:default_no_of_reasons_to_display]

                logger.info('Top 10 reasons fetched successfully')
            if export_param:
                return ExcelExportData(orders_at_risk, report_name , eReportName.OrdersAtRisk.value, headers)
        

            # return paginated_orders
            if(graph_data_param):
                response_data = top_ten_reasons
                return api_response(data=response_data, msg='Data fetched successfully', status_code=status.HTTP_200_OK);

            paginator = CustomPagination()
            paginated_response_data = paginator.paginate_queryset(orders_at_risk, request)
            return paginator.get_paginated_response(paginated_response_data, msg="Orders at risk fetched successfully", status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.info(f'An Exception has occurred in the order at risk of {str(e)}')
            return api_response(msg=f'An Exception has occurred in the order at risk because of {str(e)}',status_code=status.HTTP_400_BAD_REQUEST)

# API to Update or process stock allocation on simulation
class StockAllocationOnSimulationView(APIView):
    @swagger_auto_schema(
        manual_parameters=[
            openapi.Parameter(
                'username',
                openapi.IN_QUERY,
                description="Pass the user name",
                type=openapi.TYPE_STRING,
                
            ),
            openapi.Parameter(
                'is_simulated',
                openapi.IN_QUERY,
                description="Pass boolean value True or False for simulation",
                type=openapi.TYPE_BOOLEAN,
            ),
        ],
        responses={200: 'Success', 404: 'Not Found'}
    )
    def post(self, request, *args, **kwargs):
        try:
            # Fetch the list of all orders from Allocation Sequence table
            orders = AllocationSequence.objects.all().values('order_id','line_id','priority','sequence').order_by('priority', 'sequence')
            logger.info('Fetched orders from Allocation Sequence table')
            
            username = request.GET.get('username')
            if not username:
                logger.error("username parameter is required")
                return api_response(error="username parameter is required", status_code=status.HTTP_400_BAD_REQUEST)
            
            is_simulated = request.GET.get('is_simulated')
            if is_simulated is None:
                logger.error("is_simulated parameter is required")
                return api_response({"error": "is_simulated parameter is required"}, status=status.HTTP_400_BAD_REQUEST)

            # Convert is_simulated to a boolean
            is_simulated = is_simulated.lower() in ['true', '1', 'yes']

            if is_simulated is True:
                # Fetch excluded orders for the given username
                excluded_orders = set(ExcludedOrders.objects.filter(username=username).values_list('order_id', 'line_item'))

                # Filter out the excluded orders from the orders queryset
                orders = orders.exclude(order_id__in=[eo[0] for eo in excluded_orders], line_id__in=[eo[1] for eo in excluded_orders])
                logger.info('Excluded orders from the order data')

            # Extract order_id and line_id from allocation_orders
            allocation_order_ids = orders.values_list('order_id', 'line_id')

            order_data_items = OrderData.objects.filter(
                order_id__in=[oid for oid, lid in allocation_order_ids],
                line_id__in=[lid for oid, lid in allocation_order_ids]
            ).values('order_id', 'line_id', 'item','total_qty')

            logger.info('Fetched records from Order data table')
            
            # Create a dictionary to map (order_id, line_id) to items
            order_item_map = {(item['order_id'], item['line_id']): {'item': item['item'], 'total_qty': item['total_qty']} for item in order_data_items}

            # Append the item and total qty to respective orders
            filtered_orders = []
            for order in orders:
                key = (order['order_id'], order['line_id'])
                if key in order_item_map:
                    order['item'] = order_item_map[key]['item']
                    order['total_qty'] = order_item_map[key]['total_qty']
                    filtered_orders.append(order)

            orders = filtered_orders
            logger.info('Appended item and total qty to each order')

            # Extract item codes from orders
            item_codes = [order['item'] for order in orders]
            
            # Fetch data from EcoStock
            eco_stock_data = EcoStock.objects.filter(
                item_code__in=item_codes,
                type__in=['StockInHand', 'StockInQC', 'StockInTransit']
            ).values('item_code', 'type','plant_code__plant_code','identifier').annotate(total_qty=Sum('quantity'))
            logger.info("Fetched EcoStock data")
            
            # Create a dictionary to easily access eco stock data
            eco_stock_dict = {}
            for stock in eco_stock_data:
                item_code = stock['item_code']
                stock_type = stock['type']
                total_qty = stock['total_qty']
                identifier = stock['identifier']
                plant_code = stock['plant_code__plant_code']
                
                if item_code not in eco_stock_dict:
                    eco_stock_dict[item_code] = {'sih': 0, 'sqc': 0, 'sit': 0, 'plant_code': plant_code, 'identifier': identifier}
                
                if stock_type == 'StockInHand':
                    eco_stock_dict[item_code]['sih'] = total_qty
                elif stock_type == 'StockInQC':
                    eco_stock_dict[item_code]['sqc'] = total_qty
                elif stock_type == 'StockInTransit':
                    eco_stock_dict[item_code]['sit'] = total_qty
            
            item_batch_size_map = { data['item_code'] : data['batch_size'] for data in MasterItemProductionBatchsize.objects.filter(item_code__in = item_codes).values('item_code','batch_size')}
            bom_allocation_type = DBRSettings.objects.get(flag = 'BOM_Component_Allocation_Type')
            bom_allocation_flag = bool(int(bom_allocation_type.value)) if bom_allocation_type.value else 0
            # Append eco stock data to orders
            for order in orders:
                item_code = order['item']
                if item_code in eco_stock_dict:
                    sih = eco_stock_dict.get(item_code).get('sih')
                    sqc = eco_stock_dict.get(item_code).get('sqc')
                    sit = eco_stock_dict.get(item_code).get('sit')
                    plant_code = eco_stock_dict.get('plant_code',None)
                    identifier = eco_stock_dict.get('identifier',None)
                    order['sih'] = 0
                    order['sqc'] = 0
                    order['sit'] = 0
                    if not bom_allocation_flag and order['total_qty'] is not None: #----condition for full order allocation
                        if (sih + sqc + sit) >= order['total_qty']:
                            order_qty = order['total_qty']
                            allocate_soh = min(order_qty,sih)
                            order_qty -= allocate_soh
                            order['sih'] = allocate_soh
                            sih-=allocate_soh

                            allocate_sqc = min(order_qty,sqc)
                            order_qty -= allocate_sqc
                            order['sqc'] = allocate_sqc
                            sqc-=allocate_sqc

                            allocate_sit = min(order_qty,sit)
                            order_qty -= allocate_sit
                            order['sit'] = allocate_sit
                            sit-=allocate_sit
                    else: #---condition for batch allocation
                        item_batch_size = item_batch_size_map.get(order['item'],None)
                        if item_batch_size_map:
                            stock = sih + sqc + sit
                            if order['total_qty'] is not None and (order['total_qty'] % item_batch_size) == 0:
                                if stock>0 and stock <= order['total_qty'] and stock>item_batch_size:
                                    order_batch = math.floor(stock/item_batch_size) * item_batch_size
                                    allocable_soh = min(order_batch,sih)
                                    order_batch -= allocable_soh
                                    order['sih'] = allocable_soh
                                    sih -= allocable_soh

                                    allocable_sqc = min(order_batch,sqc)
                                    order_batch -= allocable_sqc
                                    order['sqc'] = allocable_sqc
                                    sqc -= allocable_sqc

                                    allocable_sit = min(order_batch,sit)
                                    order_batch -= allocable_sit
                                    order['sit'] = allocable_sit
                                    sit -= allocable_sit
                    order['plant_code'] = plant_code
                    order['identifier'] = identifier
                    eco_stock_dict[item_code]['sih'] = sih
                    eco_stock_dict[item_code]['sqc'] = sqc
                    eco_stock_dict[item_code]['sit'] = sit
                else:
                    order.update({'sih': 0, 'sqc': 0, 'sit': 0, 'plant_code': None, 'identifier': None})
            # Prepare BatchwiseProductionOrderAllocation instances
            batchwise_orders = []

            # Delete all existing records in BatchwiseProductionOrderAllocation table
            BatchwiseProductionOrderAllocation.objects.all().delete()
            
            for order in orders:
                plant_code = order['plant_code'] if order['plant_code'] is not None else "None"
                if order['total_qty']:
                    batchwise_order = BatchwiseProductionOrderAllocation(
                        order_id=order['order_id'],
                        line_item=order['line_id'],
                        item_code=order['item'],
                        plant_code=plant_code,
                        order_qty=order['total_qty'],
                        stock_on_hand=order['sih'] if order['sih'] else 0,
                        stock_in_qc=order['sqc'],
                        stock_in_transit=order['sit'],
                        order_remaining=order['total_qty'] - order['sih'] - order['sqc'] - order['sit'],
                        identifier=order['identifier'],
                        open_po=0
                    )
                    batchwise_orders.append(batchwise_order)
            
            logger.info('Records to the Batchwise Production Order Allocation Table added successfully')

            # Bulk create BatchwiseProductionOrderAllocation instances
            with transaction.atomic():
                BatchwiseProductionOrderAllocation.objects.bulk_create(batchwise_orders, batch_size=1000)

            #Add records to the Calulcate Production BOM Requirement Table
            production_bom_requirements = self.add_bom_requirement(orders)

            #Add records to the Batchwise Production Component Allocation/Simulation Table
            final_component_item_codes = self.add_component_allocations(is_simulated,production_bom_requirements)

            logger.info('All records added/updated successfully')
            return api_response(msg='All records added successfully', status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f'Error occurred: {e}')
            return api_response(msg=f'Error occurred: {e}', status_code=status.HTTP_400_BAD_REQUEST)
        
    #Add records to the Calculate Production BOM Requirement Table
    def add_bom_requirement(self, orders):
        # Extract order_ids and line_items from batchwise_orders
        batchwise_order_ids = [order['order_id'] for order in orders]
        batchwise_line_items = [order['line_id'] for order in orders]

        batchwise_order_allocations = BatchwiseOrderAllocation.objects.filter(
            order_id__in=batchwise_order_ids,
            line_item__in=batchwise_line_items
        ).values('order_id', 'line_item', 'item_code', 'order_remaining')
        
        # Initialize lists to store order_id, line_item, and priority
        allocations_dict = {
            (alloc['order_id'], alloc['line_item']): alloc
            for alloc in batchwise_order_allocations
        }

        matching_orders = []
        non_matching_orders = []

        for order in orders:
            if not order['total_qty']:
                continue
            order_id = order['order_id']
            line_item = order['line_id']
            expected_order_remaining = order['total_qty'] - order['sih'] - order['sqc'] - order['sit']
            # Use the dictionary for fast lookup
            matching_allocation = allocations_dict.get((order_id, line_item))
            if expected_order_remaining >= 0:
                if matching_allocation and matching_allocation['order_remaining']>0:
                    if matching_allocation['order_remaining'] == expected_order_remaining:
                        matching_orders.append({
                            'order_id': order_id,
                            'line_item': line_item,
                            'priority': order['priority'],
                            'order_remaining': expected_order_remaining,
                            'sequence': order['sequence']
                        })
                    else:
                        # multiplier = expected_order_remaining / matching_allocation['order_remaining']
                        
                        multiplier = round(matching_allocation['order_remaining'] / expected_order_remaining,2) if expected_order_remaining !=0 else 1
                        non_matching_orders.append({
                            'order_id': order_id,
                            'line_item': line_item,
                            'priority': order['priority'],
                            'order_remaining': multiplier,
                            'sequence': order['sequence']
                        })
        # Fetch CalculateBOMRequirement objects for matching_orders and non_matching_orders
        calculate_bom_requirements = CalculateBOMRequirement.objects.filter(
            Q(order_id__in=[order['order_id'] for order in matching_orders + non_matching_orders]) &
            Q(line_item__in=[order['line_item'] for order in matching_orders + non_matching_orders])
        )
        
        # Check if calculate_bom_requirements is empty
        if not calculate_bom_requirements.exists():
            logger.info('No BOM requirements found for the given orders.')
            return []
            # return api_response(msg='No BOM requirements found for the given orders in Calculate BOM Requirement table.', status_code=status.HTTP_400_BAD_REQUEST)

        # Delete all existing records in CalculateProductionBOMRequirement table
        CalculateProductionBOMRequirement.objects.all().delete()

        # Prepare CalculateProductionBOMRequirement instances
        production_bom_requirements = []

        for bom_requirement in calculate_bom_requirements:
            for order in matching_orders:
                if order['order_id'] == bom_requirement.order_id and order['line_item'] == bom_requirement.line_item:
                    production_bom_requirement = CalculateProductionBOMRequirement(
                        srl_no=bom_requirement.srl_no,
                        order_id=bom_requirement.order_id,
                        line_item=bom_requirement.line_item,
                        parent_item_code=bom_requirement.parent_item_code,
                        plant_code=bom_requirement.plant_code,
                        component_item_code=bom_requirement.component_item_code,
                        component_requirement=bom_requirement.component_requirement,
                        bom_level=bom_requirement.bom_level,
                        prev_srl_no=bom_requirement.prev_srl_no,
                        item_srl_no=bom_requirement.item_srl_no
                    )
                    production_bom_requirement.priority = order['priority']
                    production_bom_requirement.sequence = order['sequence']
                    production_bom_requirements.append(production_bom_requirement)

            for order in non_matching_orders:
                if order['order_id'] == bom_requirement.order_id and order['line_item'] == bom_requirement.line_item:
                    production_bom_requirement = CalculateProductionBOMRequirement(
                        srl_no=bom_requirement.srl_no,
                        order_id=bom_requirement.order_id,
                        line_item=bom_requirement.line_item,
                        parent_item_code=bom_requirement.parent_item_code,
                        plant_code=bom_requirement.plant_code,
                        component_item_code=bom_requirement.component_item_code,
                        component_requirement=bom_requirement.component_requirement * order['order_remaining'],
                        bom_level=bom_requirement.bom_level,
                        prev_srl_no=bom_requirement.prev_srl_no,
                        item_srl_no=bom_requirement.item_srl_no
                    )
                    production_bom_requirement.priority = order['priority']
                    production_bom_requirement.sequence = order['sequence']
                    production_bom_requirements.append(production_bom_requirement)

        # Sort production_bom_requirements by priority and sequence
        production_bom_requirements.sort(key=lambda x: (x.priority, x.sequence))

        # Bulk create CalculateProductionBOMRequirement instances
        with transaction.atomic():
            CalculateProductionBOMRequirement.objects.bulk_create(production_bom_requirements, batch_size=1000)

        logger.info('Records to the Production BOM Requirement Table added successfully')
        return production_bom_requirements

    #Add records to the Batchwise Production/Simulation Component Allocation Table
    def add_component_allocations(self, is_simulated, production_bom_requirements):
        component_details = [
            {
                'order_id': req.order_id,
                'line_item': req.line_item,
                'srl_no' : req.srl_no,
                'item_srl_no' : req.item_srl_no,
                'plant_code': req.plant_code,
                'priority': req.priority,
                'component_item_code': req.component_item_code,
                'component_requirement': req.component_requirement,
                'sequence': req.sequence
            }
            for req in production_bom_requirements
        ]
        # Create a list of Q objects for each pair of item_code and plant_code
        q_list = [
            Q(item_code=detail['component_item_code'], plant_code__plant_code=detail['plant_code'])
            for detail in component_details
        ]

        # Combine all Q objects into a single query using OR
        if len(q_list)>0:
            combined_q = reduce(or_, q_list)
        else:
            combined_q = None
        
        if not combined_q:
            return api_response(msg=f'Component and plant does not exist while allocating bom components',status_code=status.HTTP_501_NOT_IMPLEMENTED)    
    
        # Fetch data from EcoStock
        eco_stock = EcoStock.objects.filter(
            combined_q, type__in=['StockInHand', 'StockInQC', 'StockInTransit']
        ).values('item_code', 'type', 'plant_code__plant_code', 'quantity')
        logger.info('Fetched stocks records based on stock type and plant id')

        # Create a dictionary for easier lookup and update
        eco_stock_dict = {}
        for stock in eco_stock:
            key = (stock['item_code'], stock['plant_code__plant_code'], stock['type'])
            eco_stock_dict[key] = stock['quantity']

        # Create a list of Q objects for each pair of order_id, line_item, and srl_no
        batchwise_q_list = [
            Q(item_srl_no=detail['item_srl_no'], order_id=detail['order_id'], line_item=detail['line_item'])
            for detail in component_details
        ]
        # Combine all Q objects into a single query using OR
        if len(batchwise_q_list)>0:
            batchwise_combined_q = reduce(or_, batchwise_q_list)
        else:
            batchwise_combined_q = None
        
        if not batchwise_combined_q:
            return api_response(msg='There is no components for the orders',status_code=status.HTTP_501_NOT_IMPLEMENTED)
        
        # Fetch data from BatchwiseComponentAllocation records based on order id, line item, and srl_no
        batchwise_component_allocations = BatchwiseComponentAllocation.objects.filter(
            batchwise_combined_q
        )
        logger.info('Fetched batwise component allocation records based on srl no , order and line id')
        # Delete all existing records in Batchwise ProductionComponentAllocation/SimulationComponentAllocation table
        if is_simulated is True:
            BatchwiseProductionSimulationComponentAllocation.objects.all().delete()
        else:
            BatchwiseProductionComponentAllocation.objects.all().delete()

        batchwise_comp_alloc_orders = []

        # Create a dictionary to map (order_id, line_item) to component_requirement
        component_requirement_map = {
            (detail['order_id'], detail['line_item'], detail['item_srl_no']): (detail['component_requirement'], detail['priority'], detail['sequence'])
            for detail in component_details
        }

        bom_allocation_type = DBRSettings.objects.get(flag = 'BOM_Component_Allocation_Type')
        bom_allocation_flag = bool(int(bom_allocation_type.value)) if bom_allocation_type.value else 0
        
        for comp_alloc in batchwise_component_allocations:

            # Fetch component_requirement priority and sequence using order_id, line_item, and srl_no
            component_key = (comp_alloc.order_id, comp_alloc.line_item, comp_alloc.item_srl_no)
            component_requirement, priority, sequence= component_requirement_map.get(component_key, (0, None))

            # Initialize allocated quantities
            stock_on_hand_alloc = 0
            stock_in_qc_alloc = 0
            stock_in_transit_alloc = 0

            # Allocate required quantity from eco_stock
            remaining_requirement = component_requirement
            for stock_type in ['StockInHand', 'StockInQC', 'StockInTransit']:
                stock_key = (comp_alloc.item_code, comp_alloc.plant_code, stock_type)
                if stock_key in eco_stock_dict:
                    available_qty = eco_stock_dict[stock_key]
                    if not bom_allocation_flag:
                        if remaining_requirement > 0 and available_qty > 0:
                            allocation_qty = min(remaining_requirement, available_qty)
                            if stock_type == 'StockInHand':
                                stock_on_hand_alloc += allocation_qty
                            elif stock_type == 'StockInQC':
                                stock_in_qc_alloc += allocation_qty
                            elif stock_type == 'StockInTransit':
                                stock_in_transit_alloc += allocation_qty
                            remaining_requirement -= allocation_qty
                            eco_stock_dict[stock_key] -= allocation_qty

            batchwise_comp_alloc_order = BatchwiseProductionComponentAllocation(
                srl_no=comp_alloc.srl_no,
                order_id=comp_alloc.order_id,
                line_item=comp_alloc.line_item,
                item_code=comp_alloc.item_code,
                plant_code=comp_alloc.plant_code,
                parent_code=comp_alloc.parent_code,
                bom_level=comp_alloc.bom_level,
                order_qty=component_requirement,
                stock_on_hand=stock_on_hand_alloc,
                stock_in_qc=stock_in_qc_alloc,
                stock_in_transit=stock_in_transit_alloc,
                order_remaining=remaining_requirement,
                identifier=comp_alloc.identifier,
                simulated_qty=comp_alloc.simulated_qty,
                open_po=0,
                item_srl_no=comp_alloc.item_srl_no
            )
            batchwise_comp_alloc_order.priority = priority
            batchwise_comp_alloc_order.sequence = sequence
            batchwise_comp_alloc_orders.append(batchwise_comp_alloc_order)
        
        # Sort production_bom_requirements by priority and sequence
        batchwise_comp_alloc_orders.sort(key=lambda x: (x.priority, x.sequence))
        # Bulk create BatchwiseProductionComponentAllocation instances
        with transaction.atomic():
            if is_simulated is True:
                BatchwiseProductionSimulationComponentAllocation.objects.bulk_create(batchwise_comp_alloc_orders, batch_size=1000)
            else:
                BatchwiseProductionComponentAllocation.objects.bulk_create(batchwise_comp_alloc_orders, batch_size=1000)

        logger.info('Records to the Production Component Allocation Table added successfully')

# API to Update fullkit simulation
class FullKitOnSimulationView(APIView):
    @swagger_auto_schema(
        manual_parameters=[
            openapi.Parameter(
                'username',
                openapi.IN_QUERY,
                description="Pass the user name",
                type=openapi.TYPE_STRING,

            ),
            openapi.Parameter(
                'is_type',
                openapi.IN_QUERY,
                description="Pass the type whether save or cancel",
                type=openapi.TYPE_STRING,
            ),
        ],
        responses={200: 'Success', 404: 'Not Found'}
    )
    def post(self, request, *args, **kwargs):
        try:
            username = request.GET.get('username')
            if not username:
                logger.error("username parameter is required")
                return api_response(error="username parameter is required", status_code=status.HTTP_400_BAD_REQUEST)

            is_type = request.GET.get('is_type')
            if is_type is None:
                logger.error("is_type parameter is required")
                return api_response({"error": "is_type parameter is required"}, status=status.HTTP_400_BAD_REQUEST)

            if is_type == "Save":
                BatchwiseProductionComponentAllocation.objects.all().delete()
                simulation_components = BatchwiseProductionSimulationComponentAllocation.objects.all()

                # Prepare a list of new BatchwiseProductionComponentAllocation objects
                new_components = [
                    BatchwiseProductionComponentAllocation(
                        srl_no=component.srl_no,
                        order_id=component.order_id,
                        line_item=component.line_item,
                        item_code=component.item_code,
                        plant_code=component.plant_code,
                        parent_code=component.parent_code,
                        bom_level=component.bom_level,
                        order_qty=component.order_qty,
                        stock_on_hand=component.stock_on_hand,
                        stock_in_qc=component.stock_in_qc,
                        stock_in_transit=component.stock_in_transit,
                        order_remaining=component.order_remaining,
                        identifier=component.identifier,
                        simulated_qty=component.simulated_qty,
                        open_po=0,
                        item_srl_no=component.item_srl_no
                    )
                    for component in simulation_components
                ]

                # Bulk create new BatchwiseProductionComponentAllocation objects
                BatchwiseProductionComponentAllocation.objects.bulk_create(new_components, batch_size=1000)

                BatchwiseProductionSimulationComponentAllocation.objects.all().delete()
                logger.info('Simulation saved successfully')

            elif is_type == "Delete":
                BatchwiseProductionSimulationComponentAllocation.objects.all().delete()

                 # Delete records from ExcludedOrders where username matches the input username
                ExcludedOrders.objects.filter(username=username).delete()
                logger.info('Simulation canceled successfully')

            logger.info('Full kit simulation done')
            return api_response(msg='Full kit simulation done', status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f'Error occurred: {e}')
            return api_response(msg=f'Error occurred: {e}', status_code=status.HTTP_400_BAD_REQUEST)

            
class DynamicReleaseView(APIView):
    pagination_class = CustomPagination
    @swagger_auto_schema(
        operation_description='Get orders whose RM is not released and due date is present',
        manual_parameters=[
            openapi.Parameter('graph',openapi.IN_QUERY,type=openapi.TYPE_STRING,description='graph flag'),
            openapi.Parameter('ao',openapi.IN_QUERY,type=openapi.TYPE_INTEGER,description='parameter for all orders'),
            openapi.Parameter('export', openapi.IN_QUERY, type=openapi.TYPE_INTEGER, description='Excel export parameters'), 
            openapi.Parameter('report_name', openapi.IN_QUERY, type=openapi.TYPE_STRING, description='report name parameter'),
        ],
         responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No data Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )
    def get(self,request):
        return self.getdynamicrelease(request)
    
    def put(self,request):
        return self.getdynamicrelease(request,method = 'PUT')

    # def getWipDataForOrders(self,order_data, wip_order_keys , batchwise_production_allocation , route_details):
    #     try:
    #         order_data = order_data.filter(order_key__in = wip_order_keys)
    #         batchwise_production_allocation = batchwise_production_allocation.filter(order__in = wip_order_keys)
    #         production_order_keys = [data['order'] for data in batchwise_production_allocation]
    #         item_code_for_dept_mapping = set()
    #         allocated_rm = {}
    #         for data in batchwise_production_allocation:
    #             allocation_key = data['order']
    #             if allocation_key not in allocated_rm:
    #                 allocated_rm[allocation_key] = {}
    #             if data['item_code'] not in allocated_rm[allocation_key] and data['wip_on_hand']>0:
    #                 item_code_for_dept_mapping.add(data['item_code'])
    #                 allocated_rm[allocation_key][data['item_code']] = data['wip_on_hand'] 
            

    #         item_dept_mapping_data = ItemDeptMapping.objects.filter(item_code__in = item_code_for_dept_mapping).values('item_code','current_dept_id')
    #         items_with_dept = {data['item_code'] : data['current_dept_id'] for data in item_dept_mapping_data}
    #         logger.info('Fetched the dept for items of orders components')

    #         dept_in_item_dept_mapping = [data['current_dept_id'] for data in item_dept_mapping_data]
    #         ccr_information = CCRMaster.objects.filter(dept__in = dept_in_item_dept_mapping).values('dept','ccr_id','ccr_code')

    #         ccrs_in_dept = {}
    #         for ccr in ccr_information:
    #             if ccr['dept'] not in ccrs_in_dept:
    #                 ccrs_in_dept[ccr['dept']] = []
    #             ccrs_in_dept[ccr['dept']].append(ccr['ccr_code'])
    #         logger.info('Fetched the route details')

    #         filtered_order_data = order_data.filter(order_key__in = production_order_keys)
    #         wips_for_orders = {}
    #         for data in filtered_order_data:
    #             order_key = data['order_key']
    #             route = data['route']
    #             route_qs = route_details.filter(route = route)
    #             ccrs_for_this_orders = [data['ccr__ccr_code'] for data in route_qs] if route_qs else []
    #             rm_key = data['order_key']
    #             order_level_explosion_data = allocated_rm.get(rm_key,{})
    #             if order_level_explosion_data:
    #                 if order_key not in wips_for_orders:
    #                     wips_for_orders[order_key] = {}
    #                 for key,value in order_level_explosion_data.items():
    #                     dept_for_ccr = items_with_dept.get(key,None)
    #                     ccr_for_dept = ccrs_in_dept.get(dept_for_ccr,[]) if dept_for_ccr is not None else []
    #                     for ccr in ccr_for_dept:
    #                         if ccr in ccrs_for_this_orders:
    #                             wips_for_orders[order_key][ccr] = value
    #         logger.info('Fetched the wip data for orders')
    #         return api_response(data = wips_for_orders,msg='WIP data for orders',status_code=status.HTTP_200_OK)
    #     except Exception as e:
    #         logger.error(f'An Exception has occurred in the getWipDataForOrders of {str(e)}')
    #         return api_response(msg=f'An Exception has occurred in the getWipDataForOrders because of {str(e)}',status_code=status.HTTP_400_BAD_REQUEST)

    def getWipDataForOrders(self, wip_order_keys):
        try:
            # Let the DB group and sum
            line_ccr_details = (
                LineCCRDetails.objects
                .filter(order_id__in=wip_order_keys)
                .values('order', 'ccr__ccr_code', 'order_load')
            )
 
            # Convert queryset to a simple dict
            ccr_order_load = defaultdict(dict)
            for data in line_ccr_details:
                wip_key = data['order']
                ccr_code = data['ccr__ccr_code']
                order_load = data['order_load'] or 0
                ccr_order_load[wip_key][ccr_code] = order_load
 
            logger.info('Fetched the wip data for orders')
            return api_response(data = ccr_order_load, msg='WIP data for orders', status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f'An Exception has occurred in the getWipDataForOrders of {str(e)}')
            return api_response(msg=f'An Exception has occurred in the getWipDataForOrders because of {str(e)}',status_code=status.HTTP_400_BAD_REQUEST)

    def getdynamicrelease(self,request,method = 'GET'):
        try:
            headers = None
            if method == 'PUT':
                data = request.data
                headers = data.get('headers',{}) if data else None
            else:
                data = None 
            export = request.GET.get('export')
            export_param = bool(int(export)) if export else None
            report_name = request.GET.get('report_name')
            payload_data = request.data
            wip_for_orders = payload_data.get('wip',None) if data else None

            all_orders = request.GET.get('ao')
            is_graph_required = request.GET.get('graph')
            filter_data = request.data
            graph_data_param = bool(int(is_graph_required)) if is_graph_required is not None else False
            all_order_param = bool(int(all_orders)) if all_orders is not None else False
            if not all_order_param:
                excluded_order = ExcludedOrders.objects.values('order_id','line_item')
                excluded_oid = [data['order_id'] for data in excluded_order]
                excluded_lid = [data['line_item'] for data in excluded_order]
                filter_condition = {'order_id__in':excluded_oid,'line_id__in' : excluded_lid}
            else:
                filter_condition = {}

            product_permissions,location_permissions,is_admin = GetUserDetails(filter_data)
            logger.info('Permission data is fetched from the payload')

            order_data = OrderData.objects.filter(is_rm_released = False,due_date__isnull = False,vf_order_type = 'MTO').exclude(**filter_condition).values('order_id','line_id','order_key','item__item_code','item__item_type','dept__dept_name',
                        'due_date','planned_release_date','actual_released_date',
                        'order_entry_date','bpp','color','dept__dept_id',
                        'major_reason__major_reason_desc','order_value'
                        ,'minor_reason__minor_reason_desc','total_qty','pending_qty','pending_ccr_qty','allocated_fg','route','route__route_name','ccr','ccr__ccr_code','customer__cust_name',
                        'customer__cust_code','expected_due_date','computed_dd','order_stage','item__item_description',
                        'delay_days','pre_order_buffer_size','post_order_buffer_size','market_based_order_type','plant__plant_name',
                        'order_attributes','line_order_attributes','computed_line_attributes' , 'item__item_type__item_type_id','plant__plant_id'
                        ).order_by('-bpp','order_id')
            logger.info('Fetched the MTO Order data')
            
            order_data = DataPermissionFilterForOrderData(order_data,product_permissions,location_permissions,is_admin)
            logger.info('Filtered the order data based on the permissions of the user')

            if not order_data:
                return api_response(msg="There is no order available for release",status_code=status.HTTP_200_OK)

            # Applying the filter if the filter data body is present
            order_data = filter_order_data_by_params(order_data,filter_data)
            if not order_data:
                return api_response(data = {}, msg="No Data found", status_code=status.HTTP_200_OK)

            route_code = [order['route'] for order in order_data]
            
            route_details = RouteDetails.objects.filter(route__in = route_code).values('route','ccr','ccr__ccr_code','ccr__ccr_name','ccr__cumulative_wip_limit')
            fol_data = FOL_Data.objects.filter(ccr__in = [data['ccr'] for data in route_details]).values('ccr','ccr__ccr_code','ccr__ccr_name','fol_end_date','stpl_in_days')
            if graph_data_param:
                fol_df   = pd.DataFrame(list(fol_data))
                route_df = pd.DataFrame(route_details)
                merged = fol_df.merge(route_df,how='left',on='ccr',suffixes=('', '_route'))
                merged['stpl_in_days'] = merged['stpl_in_days'].fillna(0)
                clean = (merged.drop_duplicates(subset='ccr__ccr_code', keep='first').set_index('ccr__ccr_code').rename(columns={'ccr__ccr_code_route': 'ccr_code','ccr__cumulative_wip_limit': 'limit',
                    'ccr__ccr_name_route': 'ccr_name','stpl_in_days': 'wip'})[['ccr_code', 'limit', 'ccr_name', 'wip']])
                ccr_release_capacity = clean.to_dict(orient='index')    
 
                # Add fol_gap per CCR
                ccr_fol_gap_mapping = get_ccr_fol_gap_mapping()
                for ccr_code, row in ccr_release_capacity.items():
                    # match CCR by code → need CCR ID mapping
                    ccr_id = route_df.loc[route_df['ccr__ccr_code'] == ccr_code, 'ccr'].values
                    row['fol_gap'] = ccr_fol_gap_mapping.get(ccr_id[0], Decimal('0.00')) if len(ccr_id) > 0 else Decimal('0.00')
                
                return api_response(data=ccr_release_capacity, msg='Data for graph', status_code=status.HTTP_200_OK)
            
            batch_size_for_item_code = MasterItemProductionBatchsize.objects.filter(item_code__in = [data['item__item_code'] for data in order_data]).values('item_code','batch_size')
            item_codes_with_batchsize = {data['item_code']: data['batch_size'] for data in batch_size_for_item_code}
            order_keys = [data['order_key'] for data in order_data]

            batchwise_production_allocation = Order_WIPDetails.objects.filter(order__in = order_keys).values('order','item_code','dept','wip_on_hand')
            if wip_for_orders is not None:
                # return  self.getWipDataForOrders(order_data,wip_for_orders,batchwise_production_allocation = batchwise_production_allocation,route_details = route_details)
                return  self.getWipDataForOrders(wip_for_orders)
            logger.info('Fetched the BOM level wise order details')
            production_order_keys = [data['order'] for data in batchwise_production_allocation]
            
            

            logger.info('Fetched the WIP data for orders')

            logger.info('Fetched the FOl data')
            logger.info('CCR limit and wip released calculated')
            result = []
            filtered_order_data = order_data.filter(order_key__in = production_order_keys)
            for order in filtered_order_data:
                combined_data = {
                        'oid': order['order_id'],
                        'ok': order['order_key'],
                        'lid': order['line_id'],
                        'bs' : item_codes_with_batchsize.get(order['item__item_code'],None),
                        'itemt': order['item__item_code'],
                        'mbot': order['market_based_order_type'],
                        'cedd': order['expected_due_date'],
                        'cdd': order['computed_dd'],
                        'pdd' : order['planned_release_date'],
                        'in': order['item__item_code'],
                        'oq': order['total_qty'],
                        'pqty' : order['pending_qty'],
                        'pcqty' : order['pending_ccr_qty'],
                        'dn': order['dept__dept_name'],
                        'pn': order['plant__plant_name'],
                        'cn': order['customer__cust_name'],
                        'rid': order['route'],
                        'rn': order['route__route_name'],
                        'dd' : order['due_date'],
                        'afg' : order['allocated_fg'],
                        'os' : order['order_stage'],
                        'dlds' : order['delay_days'],
                        'prbs' : order['pre_order_buffer_size'],
                        'pobs' : order['post_order_buffer_size'],
                        'ccr' : order['ccr__ccr_code'],
                        'cp' : order['color'],
                        'mjd' : order['major_reason__major_reason_desc'],
                        'mid' : order['minor_reason__minor_reason_desc'],
                        'bpp' : order['bpp'],
                        'itid' : order['item__item_type__item_type_id'],
                        'plid' : order['plant__plant_id'],
                        'ide' : order['item__item_description']
                }
                line_attributes = order['line_order_attributes']
                if line_attributes:
                    combined_data.update(line_attributes)
                order_attributes = order['order_attributes']
                if order_attributes:
                    combined_data.update(order_attributes)
                computed_attributes = order['computed_line_attributes']
                if computed_attributes:
                    combined_data.update(computed_attributes)
                result.append(combined_data)

            logger.info('Dynamic release required data has been generated')
            
            if export_param and not graph_data_param:
                if report_name and headers:
                    return ExcelExportData(result,report_name, eReportName.DynamicReleaseManagement.value, headers)
                else:
                    return api_response(msg=f'report name or header is not provided', status_code=status.HTTP_400_BAD_REQUEST)

            if not graph_data_param and not export_param:
                paginator = CustomPagination()
                paginated_response_data = paginator.paginate_queryset(result, request)
                return paginator.get_paginated_response(paginated_response_data, msg="fetched successfully", status_code=status.HTTP_200_OK)
            else:
                return api_response(data=ccr_release_capacity,msg='Data for graph',status_code=status.HTTP_200_OK)
        except Exception as ex:
            logger.info(f'An Exception has occured in the dynamic release api due to {str(ex)}')
            return api_response(msg=f'An Exception has occured in the dynamic release api due to {str(ex)}',status_code=status.HTTP_400_BAD_REQUEST)


class UpdateDynamicReleaseOrderView(APIView):
    @swagger_auto_schema(
        operation_description='update the order data for the dynamic release of orders',
        request_body=openapi.Schema(
            type=openapi.TYPE_ARRAY,
            items=openapi.Schema(
                'ok',
                type=openapi.TYPE_STRING,
                description='order keys',
            )
        ),
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No data Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )
    def put(self,request):
        try:
            order_keys = request.data.get('data')
            if not order_keys:
                return api_response(msg='There must be atleast one order to be updated',status_code=status.HTTP_400_BAD_REQUEST)
            today = date.today()
            order_data = OrderData.objects.filter(order_key__in = order_keys,vf_order_type = 'MTO')
            logger.info('Data fetched that need to be updated')
            
            order_data_to_be_updated = []
            for data in order_data:
                data.is_rm_released =True
                data.actual_released_date = today
                order_data_to_be_updated.append(data)
            
            fields_to_be_updated = {
                'is_rm_released',
                'actual_released_date'
            }
            with transaction.atomic():
                if order_data_to_be_updated:
                    OrderData.objects.bulk_update(order_data_to_be_updated,fields_to_be_updated)
                    
                # bm_report_view = CreateOverallBMReportView()
                # bm_report_request = request
                # bm_report_request.data['ok'] = order_keys
                # bm_report_response = bm_report_view.post(request=bm_report_request)
                # if bm_report_response.status_code != status.HTTP_200_OK:
                #     raise Exception("BM report Data saving failed") 

                fol_api_view = UpdateFOLandSTPL()
                fol_request = request
                fol_response = fol_api_view.put(request=fol_request)
                if fol_response.status_code != status.HTTP_200_OK:
                    raise Exception("FOl update data failed")
            
            return api_response(msg='The orders has been released',status_code=status.HTTP_200_OK)

        except Exception as ex:
            logger.info(f'An Exception has occured during the updation of the order data in dynamic release due to {str(ex)}')
            return api_response(msg=f'An Exception has occured during the updation of the order data in dynamic release due to {str(ex)}',status_code=status.HTTP_400_BAD_REQUEST)


class GetLineCCRDetailsView(APIView):
    @swagger_auto_schema(
        operation_description='Get the line ccr details for the orders',
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No data Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )
    def post(self,request):
        try:
            order_keys = request.data.get('data')
            if not order_keys:
                return api_response(msg='The array of order keys cannot be empty',status_code=status.HTTP_400_BAD_REQUEST)
            line_ccr_details = LineCCRDetails.objects.filter(order__in = order_keys).values('order','order_load','ccr','pending_ccr_qty','route')
            data = {}
            for order in line_ccr_details:
                if order['order'] not in data:
                    data[order['order']] = {}
                if order['ccr'] not in data[order['order']]:
                    data[order['order']][order['ccr']] = {
                        'load' : order['order_load'],
                        'pcqty' : order['pending_ccr_qty'],
                        'rid' : order['route']
                    }
            return api_response(data = data,msg='Line CCR Details has been fetched successfully',status_code=status.HTTP_200_OK)
        except Exception as ex:
            logger.info(f'An Exception has occured in fetching the line ccr details due to {str(ex)}')
            return api_response(msg=f'An Exception has occured in fetching the line ccr details due to {str(ex)}',status_code=status.HTTP_400_BAD_REQUEST)

class ScheduleOrdersView(APIView):#DDQ assign due date , bpp and FOL and STPL
    @swagger_auto_schema(
        operation_description='Assignment of due date,bpp and fol and STPL',
        request_body=openapi.Schema(
            type=openapi.TYPE_OBJECT,
            properties={
                'orders' : openapi.Schema(
                    type=openapi.TYPE_OBJECT
                ),                
            },
        ),
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No data Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )
    def put(self,request):
        try:
            orders = request.data.get('orders')
            if not orders:
                return api_response(msg='The orders cannot be empty',status_code=status.HTTP_500_INTERNAL_SERVER_ERROR)

            order_keys = []
            for data in orders:
                order_keys.append(data['ok'])
            with transaction.atomic():
                due_date_view = AssignDueDateView()
                due_date_request = request
                due_date_request.data['orderData'] = orders
                due_date_response = due_date_view.put(request = due_date_request)
                if due_date_response.status_code != status.HTTP_200_OK:
                        raise Exception("Due date assignment failed")

                bpp_view = CalculateAndUpdateBufferPenetration()
                bpp_request = request
                bpp_request.data['orderData'] = order_keys
                bpp_response = bpp_view.put(request=bpp_request)
                if bpp_response.status_code != status.HTTP_200_OK:
                    raise Exception("Buffer penetration Calculation failed")

                bm_report_view = CreateOverallBMReportView()
                bm_report_request = request
                bm_report_request.data['ok'] = order_keys
                bm_report_response = bm_report_view.post(request=bm_report_request)
                if bm_report_response.status_code != status.HTTP_200_OK:
                    raise Exception("BM report Data saving failed")                    
                
                fol_api_view = UpdateFOLandSTPL()
                fol_request = request
                fol_response = fol_api_view.put(request=fol_request)
                if fol_response.status_code != status.HTTP_200_OK:
                    raise Exception("FOl update data failed")

                update_order_wip_data_view = UpdateOrderWIPDataView()
                update_order_wip_data_request = request
                update_order_wip_data_request.data['order_keys'] = order_keys
                update_order_wip_data_response = update_order_wip_data_view.put(request=update_order_wip_data_request)
                if update_order_wip_data_response.status_code != status.HTTP_200_OK:
                    raise Exception("Order WIP Data updation failed")   

            return api_response(msg='Bpp,due date,BM report and fol and stpl assigned successfully', status_code=status.HTTP_200_OK)

        except Exception as e:
            logger.error(f'Exception has occurred in scheduling orders due to{str(e)}')
            return api_response(msg=f'Exception has occurred in the scheduling orders view due to {str(e)}', status_code=status.HTTP_500_INTERNAL_SERVER_ERROR)


class CreateOverallBMReportView(APIView):
    @swagger_auto_schema(
        operation_description='Add newly scheduled orders to Over all BM Report',
        request_body=openapi.Schema(
                type=openapi.TYPE_OBJECT,
                properties={
                    'ok' : openapi.Schema(
                        type=openapi.TYPE_ARRAY,
                        items=openapi.Schema(
                            type=openapi.TYPE_STRING
                        ),
                        description='order keys'
                    )
                }
        ),
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No data Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )
    def post(self,request):
        try:
            if(request.POST):
                order_keys = request.POST.get('ok')
            else:
                order_keys = request.data.get('ok')

            order_data = OrderData.objects.filter(order_key__in = order_keys)
            order_ids = [data.order_id for data in order_data]
            customer_instance_map = {data.cust_code : data for data in CustomerMaster.objects.all()}
            order_computed_attributes = {data.order_id : data for data in ComputedOrderAttributes.objects.filter(order_id__in = order_ids)}
            line_computed_attributes = {(data.order_id,data.line_id) : data for data in ComputedLineAttributes.objects.filter(order_id__in = order_ids)}
            order_instances = {order.order_key : order for order in order_data}
            bm_reports_to_be_created = []
            for order in order_keys:
                order_data = order_instances.get(order,{})
                if order_data:
                    order_computed_attr = order_computed_attributes.get(order_data.order_id,{})
                    line_computed_attr = line_computed_attributes.get((order_data.order_id,order_data.line_id),{})
                    if order_data.is_rm_released == True and order_data.actual_released_date <= date.today():
                        bm_reports_to_be_created.append(
                            OverallBMReport(
                                order_key = order_data,
                                order_id = order_data.order_id,
                                line_id = order_data.line_id,
                                color = order_data.color,
                                bpp  = order_data.bpp,
                                release_date = order_data.planned_release_date,
                                due_date = order_data.due_date,
                                plant_id = order_data.plant.plant_id,
                                dept_id = order_data.dept.dept_id if order_data.dept else None,
                                dept_code = order_data.dept.dept_code if order_data.dept else None,
                                pending_qty = order_data.pending_qty,
                                pending_ccr_qty = order_data.pending_ccr_qty,
                                allocated_qty = order_data.allocated_fg,
                                major_r_id = order_data.major_reason,
                                minor_r_id = order_data.minor_reason,
                                major_r_desc = order_data.major_reason.major_reason_desc if order_data.major_reason else None,
                                minor_r_desc = order_data.minor_reason.minor_reason_desc if order_data.minor_reason else None,
                                route_name = order_data.route.route_name,
                                ccr_name = order_data.ccr.ccr_name if order_data.ccr else None,
                                item_code = order_data.item.item_code if order_data.item else None,
                                item_desc = order_data.item.item_description if order_data.item else None,
                                item_group = order_data.item.item_type.item_type if order_data.item else None,
                                order_type = order_data.vf_order_type,
                                can_finish_from_ui = order_data.can_finish_from_ui,
                                is_finished = order_data.is_line_finished,
                                delay_days = order_data.delay_days,
                                plant_name = order_data.plant.plant_name if order_data.plant else None,
                                expected_due_date  = order_data.expected_due_date,
                                cust_code = customer_instance_map.get(order_data.customer,None),
                                cust_name = order_data.customer.cust_name if order_data.customer else None,
                                actual_released_date = order_data.actual_released_date,
                                order_entry_date = order_data.order_entry_date,
                                order_value = order_data.order_value,
                                dept_ageing = 0,
                                trailing_dept = None,
                                elapsed_days = 0,
                                need_confirmation = False,
                                order_attributes = order_data.order_attributes if order_data.order_attributes else None,
                                line_order_attributes = order_data.line_order_attributes if order_data.line_order_attributes else None,
                                item_attributes = order_data.item.attributes if order_data.item.attributes else None,
                                customer_attributes = order_data.customer.attribute if order_data.customer else None,
                                oc01 = getattr(order_computed_attr, 'c01', None),
                                oc02 = getattr(order_computed_attr, 'c02', None),
                                oc03 = getattr(order_computed_attr, 'c03', None),
                                oc04 = getattr(order_computed_attr, 'c04', None),
                                oc05 = getattr(order_computed_attr, 'c05', None),
                                oc06 = getattr(order_computed_attr, 'c06', None),
                                oc07 = getattr(order_computed_attr, 'c07', None),
                                oc08 = getattr(order_computed_attr, 'c08', None),
                                oc09 = getattr(order_computed_attr, 'c09', None),
                                oc10 = getattr(order_computed_attr, 'c10', None),
                                oc11 = getattr(order_computed_attr, 'c11', None),
                                oc12 = getattr(order_computed_attr, 'c12', None),
                                oc13 = getattr(order_computed_attr, 'c13', None),
                                oc14 = getattr(order_computed_attr, 'c14', None),
                                oc15 = getattr(order_computed_attr, 'c15', None),
                                oc16 = getattr(order_computed_attr, 'c16', None),
                                oc17 = getattr(order_computed_attr, 'c17', None),
                                oc18 = getattr(order_computed_attr, 'c18', None),
                                oc19 = getattr(order_computed_attr, 'c19', None),
                                oc20 = getattr(order_computed_attr, 'c20', None),
                                lc01 = getattr(line_computed_attr, 'c01', None),
                                lc02 = getattr(line_computed_attr, 'c02', None),
                                lc03 = getattr(line_computed_attr, 'c03', None),
                                lc04 = getattr(line_computed_attr, 'c04', None),
                                lc05 = getattr(line_computed_attr, 'c05', None),
                                lc06 = getattr(line_computed_attr, 'c06', None),
                                lc07 = getattr(line_computed_attr, 'c07', None),
                                lc08 = getattr(line_computed_attr, 'c08', None),
                                lc09 = getattr(line_computed_attr, 'c09', None),
                                lc10 = getattr(line_computed_attr, 'c10', None),
                                lc11 = getattr(line_computed_attr, 'c11', None),
                                lc12 = getattr(line_computed_attr, 'c12', None),
                                lc13 = getattr(line_computed_attr, 'c13', None),
                                lc14 = getattr(line_computed_attr, 'c14', None),
                                lc15 = getattr(line_computed_attr, 'c15', None),
                                lc16 = getattr(line_computed_attr, 'c16', None),
                                lc17 = getattr(line_computed_attr, 'c17', None),
                                lc18 = getattr(line_computed_attr, 'c18', None),
                                lc19 = getattr(line_computed_attr, 'c19', None),
                                lc20 = getattr(line_computed_attr, 'c20', None)

                            )
                        )
            with transaction.atomic():
                if bm_reports_to_be_created:
                    OverallBMReport.objects.bulk_create(bm_reports_to_be_created)
            return api_response(msg='BM report has been saved successfully',status_code=status.HTTP_200_OK)
        except Exception as ex:
            return api_response(f'An Exception has occured in saving the bm report due to {str(ex)}',status_code=status.HTTP_400_BAD_REQUEST)


# Get API to fetch balance order
class GetOrderBalanceView(APIView):
    pagination_class = CustomPagination
    @swagger_auto_schema(
        operation_description='Get order balance screen data for orders',
        manual_parameters=[
            openapi.Parameter('graphflag',openapi.IN_QUERY,description='Flag for fetching graph data',type=openapi.TYPE_INTEGER),
            openapi.Parameter('ordertype',openapi.IN_QUERY,description='dropdown selection for fetching order of that type',type=openapi.TYPE_STRING),
            openapi.Parameter('export', openapi.IN_QUERY, type=openapi.TYPE_INTEGER, description='Excel export parameters'), 
            openapi.Parameter('report_name', openapi.IN_QUERY, type=openapi.TYPE_STRING, description='report name parameter'),
        ],
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )
    def get(self,request):
        return self.getOrderBalanceData(request)
    
    def put(self,request):
        return self.getOrderBalanceData(request,method = 'PUT')
    

    def getOrderBalanceData(self, request,method = 'GET'):
        try:
            graphflag =request.GET.get('graphflag')
            ordertype = request.GET.get('ordertype')
            graph_data_param = bool(int(graphflag)) if graphflag is not None else False
            order_type_param = ordertype
            filter_data = request.data
            export = request.GET.get('export')
            report_name = request.GET.get('report_name')
            export_param = bool(int(export)) if export is not None else False
            headers =  filter_data.get('headers',{})
            response_data = []
            # bpp is null is for temporary
            product_permissions,location_permissions,is_admin = GetUserDetails(filter_data)
            logger.info('Permission data is fetched from the payload')

            orders = OrderData.objects.filter(is_line_finished = False, is_rm_released = True, trailing_dept__isnull=False).values('color',
            'bpp', 'plant__plant_name', 'order_id', 'order_type__desc', 'line_id', 'item_id', 'item__item_description', 'total_qty','dept__dept_id',
            'customer__cust_code', 'customer__cust_name', 'ccr__ccr_id', 'ccr__ccr_name', 'order_key','order_value','item__item_code',
            'trailing_dept__dept_name', 'trailing_dept__dept_id', 'order_type__order_type').order_by('-bpp')
            logger.info("Orders fetched successfully")
            orders = DataPermissionFilterForOrderData(orders,product_permissions,location_permissions,is_admin)
            logger.info('Filtered the order data based on the permissions of the user')

            orders = filter_order_data_by_params(orders,filter_data)

            order_keys = []
            order_keys = [order['order_key'] for order in orders]
            tdept_ids = [order['trailing_dept__dept_id'] for order in orders]

            wip_orders = Order_WIPDetails.objects.filter(order__in = order_keys).values(
                'order_id', 'mfg_balance', 'dispatch_balance', 'dept')
            logger.info("Order details fetched successfully")

            
            tdept_ord_cnt = {}
            balance_orders = []

            dispatch_qty = 0
            pending_qty = 0

            for order in orders:
                current_wip_orders = wip_orders.filter(order = order)
                for wip_order in current_wip_orders:
                        if wip_order['mfg_balance']:
                            pending_qty += wip_order['mfg_balance']
                        if wip_order['dispatch_balance']:
                            dispatch_qty += wip_order['dispatch_balance']
                balance_orders.append({
                    'bpp': order['bpp'],
                    'plnt': order['plant__plant_name'],
                    'oid': order['order_id'],
                    'otyp': order['order_type__desc'],
                    'li_id': order['line_id'],
                    'itmc': order['item_id'],
                    'itmd': order['item__item_description'],
                    'oqty': order['total_qty'],
                    'tdept': order['trailing_dept__dept_name'],
                    'bal_mfg': pending_qty,
                    'bal_dis': dispatch_qty,
                    'cc': order['customer__cust_code'],
                    'cn': order['customer__cust_name'],
                    'clr': order['color'],
                    'tdept_id': order['trailing_dept__dept_id']
                })

            balance_to_mfg = {}
            balance_to_disp = {}

            if graph_data_param:
                trailing_dept_details  = orders.values('color','trailing_dept__dept_name').annotate(color_count = Count('color')).order_by('trailing_dept__dept_name','color')
                for dept in trailing_dept_details:
                    if dept['trailing_dept__dept_name'] not in tdept_ord_cnt:
                        tdept_ord_cnt[dept['trailing_dept__dept_name']] = {}
                    if dept['color'] not in tdept_ord_cnt[dept['trailing_dept__dept_name']]:
                        tdept_ord_cnt[dept['trailing_dept__dept_name']][dept['color']] = 0 
                    tdept_ord_cnt[dept['trailing_dept__dept_name']][dept['color']] = dept['color_count']
                logger.info("Trailing department wise orders fetched successfully")

                if order_type_param and graph_data_param:
                    orders_of_ordertype = orders.filter(order_type__order_type = order_type_param)

                    if orders_of_ordertype:
                        bal_to_dispatch = 0
                        bal_to_mfg = 0
                        for order in orders_of_ordertype:
                            for wip_order in wip_orders:
                                color = None
                                wip_dept = None
                                if order['order_key'] == wip_order['order_id'] and order['trailing_dept__dept_id'] == wip_order['dept']:
                                    color = order['color']
                                    bal_to_mfg += wip_order['mfg_balance'] if wip_order['mfg_balance'] else 0
                                    bal_to_dispatch += wip_order['dispatch_balance'] if wip_order['dispatch_balance'] else 0
                                    wip_dept = order['trailing_dept__dept_name']

                                if wip_dept and color:
                                    if wip_dept not in balance_to_mfg:
                                        balance_to_mfg[wip_dept] = {}

                                    if wip_dept not in balance_to_disp:
                                        balance_to_disp[wip_dept] = {}

                                    if color not in balance_to_mfg[wip_dept]:
                                        balance_to_mfg[wip_dept][color] = 0 

                                    if color not in balance_to_disp[wip_dept]:
                                        balance_to_disp[wip_dept][color] = 0 

                                    balance_to_mfg[wip_dept][color] = bal_to_mfg
                                    balance_to_disp[wip_dept][color] = bal_to_dispatch
                    logger.info("Trailing department wise balance to manufacture and balance to disptach is calculated successfully for orders of specific order type")
                response_data.append({
                    'tdept_ord_cnt' : tdept_ord_cnt,
                    'mfg': balance_to_mfg,
                    'disp': balance_to_disp
                })
                return api_response(data = response_data,msg='Line CCR Details has been fetched successfully',status_code=status.HTTP_200_OK)
            if export_param :
                return ExcelExportData(balance_orders, report_name , eReportName.OrderBalance.value, headers)

            paginator = CustomPagination()
            paginated_response_data = paginator.paginate_queryset(balance_orders, request)

            logger.info("Returning the paginated response")
            return paginator.get_paginated_response(paginated_response_data, msg="Data fetched successfully", status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f"Exception occurred: {str(e)}")
            return api_response(error=f"Object does not exist: {str(e)}", status_code=status.HTTP_400_BAD_REQUEST)

class DeptWiseBMReportView(APIView):
    pagination_class = CustomPagination
    @swagger_auto_schema(
        operation_description='Get department-wise BM report data',
        manual_parameters=[
            openapi.Parameter('avawip', openapi.IN_QUERY, type=openapi.TYPE_INTEGER, description='Order with full WIP', required=True),
            openapi.Parameter('analytics', openapi.IN_QUERY, type=openapi.TYPE_INTEGER, description='Parameters for analytics'),
            openapi.Parameter('export', openapi.IN_QUERY, type=openapi.TYPE_INTEGER, description='Excel export parameters'), 
            openapi.Parameter('report_name', openapi.IN_QUERY, type=openapi.TYPE_STRING, description='report name parameter'),
        ],
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No data found"),
            400: openapi.Response(description="Bad request"),
        }
    )
    def get(self,request):
        return self.getDeptWiseBMreport(request)
    
    def put(self,request):
        return self.getDeptWiseBMreport(request,method = 'PUT')

    def getAnalyticsData(self, request):
        try:
            custom_color_order = ["BLACK", "RED", "YELLOW", "GREEN", "BLUE", "WHITE"]
            analytics_data = BMReportAnalytics.objects.values()
            analytic_data_map = defaultdict(lambda: defaultdict(lambda: {'tc': 0, 'yc': 0}))
            for data in analytics_data:
                type = data['type']
                color = data['color'].upper()                
                analytic_data_map[type][color]['tc'] += data.get('today_count', 0) if data.get('today_count', 0) else 0
                analytic_data_map[type][color]['yc'] += data.get('yesterday_count', 0) if data.get('yesterday_count', 0) else 0
                analytic_data_map[type]['total']['tc'] += data.get('today_count', 0) if data.get('today_count', 0) else 0
                analytic_data_map[type]['total']['yc'] += data.get('yesterday_count', 0) if data.get('yesterday_count', 0) else 0

            for type, color_data in analytic_data_map.items():
                total_tc = color_data['total']['tc']
                total_yc = color_data['total']['yc']
                color_data.pop('total')
                
                for color in color_data:
                    color_data[color]['tcp'] = round((color_data[color]['tc'] / total_tc) * 100, 2) if total_tc != 0 else 0
                    color_data[color]['ycp'] = round((color_data[color]['yc'] / total_yc) * 100, 2) if total_yc != 0 else 0
                
                sorted_colors = dict(
                    sorted(
                        color_data.items(),
                        key=lambda item: custom_color_order.index(item[0]) if item[0] in custom_color_order else float('inf')
                    )
                )
                analytic_data_map[type] = sorted_colors

            return api_response(data=analytic_data_map, msg='Data has been fetched successfully', status_code=status.HTTP_200_OK)
        except Exception as e:
            return api_response(msg=f'An Exception has occurred due to {str(e)}', status_code=status.HTTP_400_BAD_REQUEST)


    def getDeptWiseBMreport(self, request,method = 'GET'):
        try:
            headers = None
            if method == 'PUT':
                data = request.data
                headers = data.get('headers',{}) if data else None
            else:
                data = None 
            export = request.GET.get('export')
            export_param = bool(int(export)) if export else None
            
            isBomExplosion_param = request.GET.get('isBomExplosion')
            isBomExplosion = bool(int(isBomExplosion_param)) if isBomExplosion_param else False

            report_name = request.GET.get('report_name')

            all_data = request.GET.get('alldata')
            all_data_param = bool(int(all_data)) if all_data is not None else False
            wip_available = request.GET.get('avawip')
            analytics = request.GET.get('analytics')
            analytics_param = bool(int(analytics)) if analytics is not None else False
            wip_available_param = bool(int(wip_available)) if wip_available else None
            


            if analytics_param:
                return self.getAnalyticsData(request)
            
            page_number = int(request.GET.get('page'))
            page_size = int(request.GET.get('page_size'))

            if method == 'PUT':
                filter_data = request.data
            else:
                filter_data = None
            data_for_permission = request.data
            product_permissions,location_permissions,is_admin = GetUserDetails(data_for_permission)
            logger.info('Permission data is fetched from the payload')
            # Query the required fields from OrderData
            wip_sum_subquery = None
            if all_data_param:
                wip_sum_subquery = Order_WIPDetails.objects.filter(
                    order=OuterRef('order_key')
                ).values('order').annotate(
                    total_wip=Sum('wip_on_hand')
                ).filter(
                    total_wip__gt=0
                ).values('order')  
            else:
                wip_sum_subquery = Order_WIPDetails.objects.none()

            order_data = OverallBMReport.objects.all().annotate(in_batchwise_allocation=Exists(
                        BatchwiseComponentAllocation.objects.filter(
                            order_id=OuterRef('order_id'),
                            line_item=OuterRef('line_id')
                        )
                    ),has_wip = Exists(wip_sum_subquery)).values(
                        'order_id','line_id','order_key',  'item_code', 'plant_id',  
                        'dept_id',  'due_date','release_date',  'actual_released_date',
                        'order_entry_date','buffer_days',  'bpp', 'color',
                        'delay_days','need_confirmation',  'major_r_desc',  'minor_r_desc', 
                        'pending_qty','allocated_qty', 'route_name',  'ccr_name',  'expected_due_date',  
                        'cust_name','order_value','order_attributes',
                        'line_order_attributes','order_type', 'dept_code',  'plant_name',  
                        'route_name'  ,'item_desc','cust_code','major_r_id','minor_r_id','dept_ageing','close_type__close_type', 
                        'pending_ccr_qty', 'computed_line_attributes', 'item_attributes' ,'in_batchwise_allocation'
            ).order_by( '-bpp','-in_batchwise_allocation', 'order_id').distinct()
            

            order_data = DataPermissionFilter(order_data,product_permissions,location_permissions,is_admin)  
            logger.info('Filtered the order data based on the permissions of the user')

            if filter_data:
                order_data = filter_overall_bm_report_data_by_params(order_data,filter_data)
            
            
            if wip_available_param:
                order_data = order_data.filter(has_wip=True)
                logger.info('Filtered the order data to include only those with WIP')
            
            if not export_param:
                record_count , nop = get_order_information(order_data, page_number, page_size)
                order_data = get_pagewise_data(order_data, page_number, page_size) 
            
            logger.info('Filtered the order data to include only those with WIP')
            
            order_attr_map = {
                data['order_key']: {
                    **(data.get('order_attributes') or {}),
                    **(data.get('line_order_attributes') or {}),
                    **(data.get('item_attributes') or {}),
                    **(data.get('computed_line_attributes') or {})
                }
                for data in order_data if data.get('order_key')
            }

            if not order_data:
                return api_response(msg="There is no order  available",status_code=status.HTTP_200_OK)
            logger.info('Filtered the order data based on the filter parameters')

            order_data_df = pd.DataFrame(list(order_data))
            if order_data_df.empty:
                return api_response(msg="There is no order  available",status_code=status.HTTP_200_OK)
            
            dept_ids = order_data_df['dept_id'].unique().tolist()
            plant_ids = order_data_df['plant_id'].unique().tolist()
            order_keys = order_data_df['order_key'].unique().tolist()
            orders_plant_details = pd.DataFrame(list(PlantMaster.objects.filter(plant_id__in=plant_ids).values('plant_id', 'plant_name','plant_code')),columns = [
                'plant_id', 'plant_name', 'plant_code'
            ])
            order_data_df = order_data_df.merge(orders_plant_details, left_on='plant_id', right_on='plant_id', how='left',suffixes=('', '_plant_details'))
            order_batch_details_map = OrderBatchDetails.objects.filter(order_key__in=order_keys).values('order_key')
            order_batch_details_df = pd.DataFrame(list(order_batch_details_map) , columns=['order_key'])
            logger.info('Fetched order data')
            
            order_wip_details = Order_WIPDetails.objects.filter(order__in=order_keys).values('wip_on_hand','mfg_balance','elapsed_days','order','dept')
            logger.info('Fetched order WIP data')

            orders_with_wip = []
            order_elapsed_days_map = {}
            
            wip_data_df = pd.DataFrame(list(order_wip_details), columns = ['wip_on_hand', 'mfg_balance', 'elapsed_days', 'order', 'dept'])
            wip_data_df.rename(columns={
                'wip_on_hand': 'woh',
                'mfg_balance': 'mfg',
                'elapsed_days': 'ed'
            }, inplace=True)
            if not wip_data_df.empty:
                wip_data_df = wip_data_df.groupby('order').agg({
                    'woh': 'sum',
                    'mfg': 'sum',
                    'ed': 'sum'
                }).reset_index()

                logger.info('Fetched order WIP cumulative data')


                orders_with_wip = wip_data_df[wip_data_df['woh'] > 0]['order'].unique().tolist()
                logger.info('Order that needed to be considered are calculated')
            
            order_elapsed_days = order_wip_details.values('order', 'dept', 'elapsed_days')
            order_elapsed_days_map = {(data['order'], data['dept']): data['elapsed_days'] for data in order_elapsed_days}
            logger.info('Fetched order and department-wise elapsed days')            
            logger.info('Filtered those orders whose WIP was available')

            #collect order remarks data
            today_remark_subquery = BMReportRemarks.objects.filter(
                order=OuterRef('order'),
                added_on=date.today()
            ).order_by('-added_on').values('remark')[:1]

            latest_remark_subquery = BMReportRemarks.objects.filter(
                order=OuterRef('order'),
                added_on__lte=datetime.now()
            ).order_by('-added_on').values('remark')[:1]

            # Annotate the queryset to get today's remark and the max date remark
            remarks = BMReportRemarks.objects.filter(order__in=order_keys).values('order' ).annotate(
                today_remark=Coalesce(Subquery(today_remark_subquery, remark=CharField()), Value('')),
                latest_remark=Coalesce(Subquery(latest_remark_subquery, output_field=CharField()), Value(''))
            ).distinct()
            logger.info('Fetched today''s remark and latest remark for each order on BM report')

            remark_data_df = pd.DataFrame(list(remarks), columns=['order', 'today_remark', 'latest_remark'])
            # if not remark_data_df.empty:
            order_data_df = order_data_df.merge(remark_data_df, left_on='order_key', right_on='order', how='left')
            order_data_df.rename(columns={'today_remark': 'r', 'latest_remark': 'lr'}, inplace=True)
            
            logger.info('Merged order data with remarks data')
            
            # if not order_batch_details_df.empty:
            order_data_df = order_data_df.merge(order_batch_details_df, left_on='order_key', right_on='order_key', how='left' , suffixes=('', '_batch_details'))
            if 'order_key_batch_details' not in order_data_df.columns:
                order_data_df['order_key_batch_details'] = None
            order_data_df['ha'] = order_data_df[order_data_df['order_key_batch_details'].notnull()]['order_key_batch_details'].apply(lambda x: True if x else False)

            # if not wip_data_df.empty:
            order_data_df = order_data_df.merge(wip_data_df, left_on='order_key', right_on='order', how='left')
            logger.info('Merged order data with batch details data')
            
            column_map = {
                'bpp': 'bpp',
                'order_type': 'ot',
                'color': 'cl',
                'ccr_name': 'ccr',
                'order_id': 'oid',
                'line_id': 'lid',
                'dept_id': 'did',
                'order_key': 'ok',
                'item_code': 'ic',
                'item_desc': 'id',
                'allocated_qty': 'aq',
                'pending_qty': 'pq',
                'major_r_desc': 'maj',
                'minor_r_desc': 'min',
                'plant_name': 'pn',
                'cust_name': 'cn',
                'cust_code': 'cc',
                'due_date': 'dd',
                'expected_due_date': 'crdd',
                'release_date': 'rd',
                'actual_released_date': 'ard',
                'route_name': 'rot',
                'elapsed_days': 'ed',
                'dept_ageing': 'da',
                'r': 'r',
                'lr': 'lr',
                'close_type__close_type': 'ct',
                'pending_ccr_qty': 'pcq',
                'oq' : 'oq',
                'rm' : 'rm',
                'ha' : 'ha',
                'woh': 'woh',
                'mfg': 'mfg',
                'plant_code': 'plc'
            }
            # order_data_df.fillna(None , inplace = True)
            order_data_df['oq'] = order_data_df[['allocated_qty', 'pending_qty']].sum(axis=1)
            order_data_df['rm'] =  [[] for _ in range(len(order_data_df))]
            order_data_df = order_data_df.rename(columns=column_map)
            order_data_df = order_data_df[column_map.values()]
            order_data_df = order_data_df.astype(object).where(pd.notna(order_data_df), None)
            data_for_grid = order_data_df.to_dict(orient='records')

            for data in data_for_grid:
                data.update(order_attr_map.get(data['ok'], {}))
                elapsed_days = order_elapsed_days_map.get((data['ok'], data['did']), None)
                data['ed'] = elapsed_days            
            if export_param and not all_data_param:
                if report_name and headers:
                    order_ids = []
                    line_ids = []
                    if isBomExplosion:
                        for item in data_for_grid:
                            order_id = item.get('oid')
                            line_id = item.get('lid')
                            order_ids.append(order_id)
                            line_ids.append(line_id)
                            # if not order_id or not line_id:
                        bom_explosion_view = BomLevelExplosionForExcelExportView()
                        bom_query_dict  = request
                        bom_query_dict.data['oids'] = order_ids
                        bom_query_dict.data['lids'] = line_ids
                        bom_reponse = bom_explosion_view.post(request=bom_query_dict)
                        if bom_reponse.status_code == status.HTTP_200_OK:
                            bom_explosion_data = bom_reponse.data.get('data',{})
                        else:
                            bom_explosion_data = {}

                        if bom_explosion_data :
                            for item in data_for_grid:
                                rm_key = (item.get('oid'),item.get('lid'))
                                item['bomexplosion'] = bom_explosion_data.get(rm_key,[])

                    return CustomExcelExport(
                    data_for_grid,
                    report_name,
                    headers,
                    isGrouped=True,
                    isChildren=isBomExplosion,
                    child_element=eChildName.bomexplosion.value,
                    name_of_report_parent=eReportName.DeptWiseReport.value,
                    name_of_report_child=eReportName.bom_explosion.value
                )
                else:
                    return api_response(msg=f'report name or header is not provided', status_code=status.HTTP_400_BAD_REQUEST)
            
            if all_data_param and export_param:
                return api_response(data = {'result' : data_for_grid} , msg='Dept Wise data for excel export fetched successfully',status_code=status.HTTP_200_OK)
            elif all_data_param:
                return api_response(data = {'nop' : nop , 'count' : record_count , 'result' : data_for_grid},msg='Data for overall BM report fetched',status_code=status.HTTP_200_OK)
            paginator = MTOPagination()
            paginated_response_data = paginator.create_paginated_response(request , data_for_grid , nop= nop, count=record_count)
            logger.info("Dept-wise BM report data has been fetched successfully")
            return api_response(data = paginated_response_data, msg="Dept Wise data fetched successfully", status_code=status.HTTP_200_OK)
        except Exception as ex:
            logger.info(f'An exception occurred while fetching details for dept-wise BM report due to {str(ex)}')
            return api_response(msg=f'An exception occurred while fetching details for dept-wise BM report due to {str(ex)}', status_code=status.HTTP_400_BAD_REQUEST)

    # def getDeptWiseBMreport_old(self, request,method = 'GET'):
    #     try:
    #         headers = None
    #         if method == 'PUT':
    #             data = request.data
    #             headers = data.get('headers',{}) if data else None
    #         else:
    #             data = None 
    #         export = request.GET.get('export')
    #         export_param = bool(int(export)) if export else None
    #         report_name = request.GET.get('report_name')

    #         all_data = request.GET.get('alldata')
    #         all_data_param = bool(int(all_data)) if all_data is not None else None
    #         wip_available = request.GET.get('avawip')
    #         analytics = request.GET.get('analytics')
    #         analytics_param = bool(int(analytics)) if analytics is not None else False
    #         wip_available_param = bool(int(wip_available)) if wip_available else None
            


    #         if analytics_param:
    #             return self.getAnalyticsData(request)
            
    #         page_number = int(request.GET.get('page'))
    #         page_size = int(request.GET.get('page_size'))

    #         if method == 'PUT':
    #             filter_data = request.data
    #         else:
    #             filter_data = None
    #         data_for_permission = request.data
    #         product_permissions,location_permissions,is_admin = GetUserDetails(data_for_permission)
    #         logger.info('Permission data is fetched from the payload')
    #         # Query the required fields from OrderData
    #         wip_exists = None
    #         if all_data_param:
    #             wip_exists = Order_WIPDetails.objects.filter(order__in = OuterRef('order_key'))
    #         else:
    #             wip_exists = Order_WIPDetails.objects.none()

    #         order_data = OverallBMReport.objects.all().annotate(in_batchwise_allocation=Exists(
    #                     BatchwiseComponentAllocation.objects.filter(
    #                         order_id=OuterRef('order_id'),
    #                         line_item=OuterRef('line_id')
    #                     )
    #                 ),has_wip = Exists(wip_exists)).values(
    #                     'order_id','line_id','order_key',  'item_code', 'plant_id',  
    #                     'dept_id',  'due_date','release_date',  'actual_released_date',
    #                     'order_entry_date','buffer_days',  'bpp', 'color',
    #                     'delay_days','need_confirmation',  'major_r_desc',  'minor_r_desc', 
    #                     'pending_qty','allocated_qty', 'route_name',  'ccr_name',  'expected_due_date',  
    #                     'cust_name','order_value','order_attributes',
    #                     'line_order_attributes','order_type', 'dept_code',  'plant_name',  
    #                     'route_name'  ,'item_desc','cust_code','major_r_id','minor_r_id','dept_ageing','close_type__close_type', 
    #                     'pending_ccr_qty', 'computed_line_attributes', 'item_attributes' ,'in_batchwise_allocation'
    #         ).order_by( '-bpp','-in_batchwise_allocation', 'order_id').distinct()
            

    #         order_data = DataPermissionFilter(order_data,product_permissions,location_permissions,is_admin)  
    #         logger.info('Filtered the order data based on the permissions of the user')

    #         if filter_data:
    #             order_data = filter_overall_bm_report_data_by_params(order_data,filter_data)
            
    #         record_count , nop = getOrderInformation(order_data, page_number, page_size)

    #         order_data = getPageWiseData(order_data, page_number, page_size) 
    #         logger.info('Filtered the order data to include only those with WIP')
            
    #         if wip_available_param:
    #             order_data = order_data.filter(has_wip=True)
    #             logger.info('Filtered the order data to include only those with WIP')
            
    #         order_attr_map = {
    #             data['order_key']: {
    #                 **(data.get('order_attributes') or {}),
    #                 **(data.get('line_order_attributes') or {}),
    #                 **(data.get('item_attributes') or {}),
    #                 **(data.get('computed_line_attributes') or {})
    #             }
    #             for data in order_data if data.get('order_key')
    #         }

    #         if not order_data:
    #             return api_response(msg="There is no order  available",status_code=status.HTTP_200_OK)
    #         logger.info('Filtered the order data based on the filter parameters')

    #         order_data_df = pd.DataFrame(list(order_data))
    #         if order_data_df.empty:
    #             return api_response(msg="There is no order  available",status_code=status.HTTP_200_OK)
            
    #         dept_ids = order_data_df['dept_id'].unique().tolist()
    #         plant_ids = order_data_df['plant_id'].unique().tolist()
    #         order_keys = order_data_df['order_key'].unique().tolist()
    #         order_batch_details_map = OrderBatchDetails.objects.filter(order_key__in=order_keys).values('order_key')
    #         order_batch_details_df = pd.DataFrame(list(order_batch_details_map) , columns=['order_key'])
    #         logger.info('Fetched order data')
            
    #         order_wip_details = Order_WIPDetails.objects.filter(order__in=order_keys).values('wip_on_hand','mfg_balance','elapsed_days','order','dept')
    #         logger.info('Fetched order WIP data')

    #         orders_with_wip = []
    #         order_elapsed_days_map = {}
            
    #         wip_data_df = pd.DataFrame(list(order_wip_details), columns = ['wip_on_hand', 'mfg_balance', 'elapsed_days', 'order', 'dept'])
    #         wip_data_df.rename(columns={
    #             'wip_on_hand': 'woh',
    #             'mfg_balance': 'mfg',
    #             'elapsed_days': 'ed'
    #         }, inplace=True)
    #         if not wip_data_df.empty:
    #             wip_data_df = wip_data_df.groupby('order').agg({
    #                 'woh': 'sum',
    #                 'mfg': 'sum',
    #                 'ed': 'sum'
    #             }).reset_index()

    #             logger.info('Fetched order WIP cumulative data')


    #             orders_with_wip = wip_data_df[wip_data_df['woh'] > 0]['order'].unique().tolist()
    #             logger.info('Order that needed to be considered are calculated')
            
    #         order_elapsed_days = order_wip_details.values('order', 'dept', 'elapsed_days')
    #         order_elapsed_days_map = {(data['order'], data['dept']): data['elapsed_days'] for data in order_elapsed_days}
    #         logger.info('Fetched order and department-wise elapsed days')            
    #         # if wip_available_param:
               
    #             # for data in order_wip_details:
    #             #     if data['order'] not in wip_data:
    #             #         wip_data[data['order']] = {
    #             #             'woh': 0,
    #             #             'mfg': 0,
    #             #             'ed': 0
    #             #         }
    #             #     wip_data[data['order']]['woh'] += data['wip_on_hand'] if data['wip_on_hand'] else 0
    #             #     wip_data[data['order']]['mfg'] += data['mfg_balance'] if data['mfg_balance'] else 0
    #             #     wip_data[data['order']]['ed'] += data['elapsed_days'] if data['elapsed_days'] else 0
    #             # logger.info('Fetched order WIP cumulative data')

    #             # for order_key,values in wip_data.items():
    #             #     if values.get('woh') > 0:
    #             #         orders_with_wip.append(order_key)
    #             # logger.info('Order that needed to be considered are calculated')

    #         # if wip_available_param:
    #         #     filter_condition = {'order_key__in': orders_with_wip}
    #         # else:
    #         #     filter_condition = {}
            
    #         # item_desc_map = {data['item_code'] : data['item_description'] for data in ItemMaster.objects.values('item_code','item_description')}
            
    #         # order_data = order_data.filter(**filter_condition)
    #         logger.info('Filtered those orders whose WIP was available')

    #         #collect order remarks data
    #         order_remarks_map = {}
    #         today_remark_subquery = BMReportRemarks.objects.filter(
    #             order=OuterRef('order'),
    #             added_on=date.today()
    #         ).order_by('-added_on').values('remark')[:1]

    #         latest_remark_subquery = BMReportRemarks.objects.filter(
    #             order=OuterRef('order'),
    #             added_on__lte=datetime.now()
    #         ).order_by('-added_on').values('remark')[:1]

    #         # Annotate the queryset to get today's remark and the max date remark
    #         remarks = BMReportRemarks.objects.filter(order__in=order_keys).values('order' ).annotate(
    #             today_remark=Coalesce(Subquery(today_remark_subquery, remark=CharField()), Value('')),
    #             latest_remark=Coalesce(Subquery(latest_remark_subquery, output_field=CharField()), Value(''))
    #         ).distinct()
    #         logger.info('Fetched today''s remark and latest remark for each order on BM report')

    #         # remark_data = list(remarks)
    #         # for data in remark_data:
    #         #     if data['order'] not in order_remarks_map:
    #         #         order_remarks_map[data['order']] = {
    #         #             'r':  data['today_remark'],
    #         #             'lr': data['latest_remark']
    #         #         }
    #         # logger.info('created order wise remarks dictionary')

    #         remark_data_df = pd.DataFrame(list(remarks), columns=['order', 'today_remark', 'latest_remark'])
    #         # if not remark_data_df.empty:
    #         order_data_df = order_data_df.merge(remark_data_df, left_on='order_key', right_on='order', how='left')
    #         order_data_df.rename(columns={'today_remark': 'r', 'latest_remark': 'lr'}, inplace=True)
            
    #         logger.info('Merged order data with remarks data')
            
    #         # if not order_batch_details_df.empty:
    #         order_data_df = order_data_df.merge(order_batch_details_df, left_on='order_key', right_on='order_key', how='left' , suffixes=('', '_batch_details'))
    #         if 'order_key_batch_details' not in order_data_df.columns:
    #             order_data_df['order_key_batch_details'] = None
    #         order_data_df['ha'] = order_data_df[order_data_df['order_key_batch_details'].notnull()]['order_key_batch_details'].apply(lambda x: True if x else False)

    #         # if not wip_data_df.empty:
    #         order_data_df = order_data_df.merge(wip_data_df, left_on='order_key', right_on='order', how='left')
    #         logger.info('Merged order data with batch details data')
            
    #         column_map = {
    #             'bpp': 'bpp',
    #             'order_type': 'ot',
    #             'color': 'cl',
    #             'ccr_name': 'ccr',
    #             'order_id': 'oid',
    #             'line_id': 'lid',
    #             'dept_id': 'did',
    #             'order_key': 'ok',
    #             'item_code': 'ic',
    #             'item_desc': 'id',
    #             'allocated_qty': 'aq',
    #             'pending_qty': 'pq',
    #             'major_r_desc': 'maj',
    #             'minor_r_desc': 'min',
    #             'plant_name': 'pn',
    #             'cust_name': 'cn',
    #             'cust_code': 'cc',
    #             'due_date': 'dd',
    #             'expected_due_date': 'crdd',
    #             'release_date': 'rd',
    #             'route_name': 'rot',
    #             'elapsed_days': 'ed',
    #             'dept_ageing': 'da',
    #             'r': 'r',
    #             'lr': 'lr',
    #             'close_type__close_type': 'ct',
    #             'pending_ccr_qty': 'pcq',
    #             'oq' : 'oq',
    #             'rm' : 'rm',
    #             'ha' : 'ha',
    #             'woh': 'woh',
    #             'mfg': 'mfg'
    #         }
    #         # order_data_df.fillna(None , inplace = True)
    #         order_data_df['oq'] = order_data_df[['allocated_qty', 'pending_qty']].sum(axis=1)
    #         order_data_df['rm'] =  [[] for _ in range(len(order_data_df))]
    #         order_data_df = order_data_df.rename(columns=column_map)
    #         order_data_df = order_data_df[column_map.values()]
    #         order_data_df = order_data_df.astype(object).where(pd.notna(order_data_df), None)
    #         data_for_grid = order_data_df.to_dict(orient='records')

    #         for data in data_for_grid:
    #             data.update(order_attr_map.get(data['ok'], {}))
    #             elapsed_days = order_elapsed_days_map.get((data['ok'], data['did']), None)
    #             data['ed'] = elapsed_days


    #         # data_for_grid = []
    #         # for order in order_data:
    #         #     wip = wip_data.get(order['order_key'], {})
    #         #     elapsed_days = order_elapsed_days_map.get((order['order_key'], order['dept_id']), None)
    #         #     order_remarks = order_remarks_map.get(order['order_key'],{})
    #         #     order_batch_details = order_batch_details_map.get(order['order_key'],{})
    #         #     high_ageing_dept_flag = False
    #         #     if order_batch_details:
    #         #         high_ageing_dept_flag = True
    #         #     order_qty = 0
    #         #     if order.get('allocated_qty') and order.get('pending_qty'):
    #         #         order_qty = (order.get('allocated_qty',0) + order.get('pending_qty',0))  
    #         #     elif order.get('allocated_qty'):
    #         #         order_qty = order.get('allocated_qty')
    #         #     else:
    #         #         order_qty= order.get('pending_qty')
    #         #     combined_data = {
    #         #         'bpp': order['bpp'],
    #         #         'ot': order['order_type'],
    #         #         'cl' : order['color'],
    #         #         'ccr' : order['ccr_name'],
    #         #         'oid': order['order_id'],
    #         #         'lid': order['line_id'],
    #         #         'did' : order['dept_id'],
    #         #         'ok': order['order_key'],
    #         #         'ic': order['item_code'],
    #         #         'id': order['item_desc'],
    #         #         'oq': order_qty,
    #         #         'maj' : order['major_r_desc'],
    #         #         'min' : order['minor_r_desc'],
    #         #         'woh': wip.get('woh', 0),
    #         #         'mfg': wip.get('mfg', 0),
    #         #         'td': dept_names_map.get(order['dept_id'],None) if order['dept_id'] else None,
    #         #         'pn': order['plant_name'] if order['plant_name'] else None,
    #         #         'cn': order['cust_name'] if order['cust_name'] else None,
    #         #         'pn': order['plant_name'] if order['plant_name'] else None,
    #         #         'cc': order['cust_code'] if order['cust_code'] else None,
    #         #         'dd': order['due_date'],
    #         #         'crdd': order['expected_due_date'],
    #         #         'rd': order['release_date'],
    #         #         'rot': order['route_name'] if order['route_name'] else None,
    #         #         'ed': wip.get('ed',0),
    #         #         'ha' : high_ageing_dept_flag,
    #         #         'da': order['dept_ageing'],
    #         #         'r' : order_remarks.get('r',None),
    #         #         'lr' : order_remarks.get('lr',None),
    #         #         'ct' : order['close_type__close_type'],
    #         #         'pcq' : order['pending_ccr_qty'],
    #         #         'plc' : plant_names_map.get(order['plant_id'],None) if order['plant_id'] else None,
    #         #         'rm': []
    #         #     }
    #         #     line_attribute = order['line_order_attributes']
    #         #     if line_attribute:
    #         #         combined_data.update(line_attribute)
    #         #     order_attribute = order['order_attributes']
    #         #     if order_attribute:
    #         #         combined_data.update(order_attribute)
    #         #     computed_attribute = order['computed_line_attributes']
    #         #     if computed_attribute:
    #         #         combined_data.update(computed_attribute)
    #         #     item_attributes = order['item_attributes']
    #         #     if item_attributes:
    #         #         combined_data.update(item_attributes)
    #         #     data_for_grid.append(combined_data)
    #         # if filter_data is not None :
    #         #     data_for_grid = filter_attribute_data_by_params(data_for_grid, filter_data)
            
            
    #         if export_param and not all_data_param:
    #             if report_name and headers:
    #                 return ExcelExportData(data_for_grid,report_name,headers)
    #             else:
    #                 return api_response(msg=f'report name or header is not provided', status_code=status.HTTP_400_BAD_REQUEST)
    #         if all_data_param:
    #             return api_response(data = {'nop' : nop , 'count' : record_count , 'result' : data_for_grid},msg='Data for overall BM report fetched',status_code=status.HTTP_200_OK)
    #         paginator = MTOPagination()
    #         paginated_response_data = paginator.create_paginated_response(request , data_for_grid , nop= nop, count=record_count)
    #         logger.info("Dept-wise BM report data has been fetched successfully")
    #         return api_response(data = paginated_response_data, msg="Dept Wise data fetched successfully", status_code=status.HTTP_200_OK)
    #     except Exception as ex:
    #         logger.info(f'An exception occurred while fetching details for dept-wise BM report due to {str(ex)}')
    #         return api_response(msg=f'An exception occurred while fetching details for dept-wise BM report due to {str(ex)}', status_code=status.HTTP_400_BAD_REQUEST)



class DepartmentWiseWIPForOrdersView(APIView):
    @swagger_auto_schema(
        operation_description='Get WIP data for specific orders dept wise',
        manual_parameters=[
            openapi.Parameter(
                'ok', 
                openapi.IN_QUERY, 
                type=openapi.TYPE_ARRAY, 
                items=openapi.Items(type=openapi.TYPE_STRING),
                description='Array of order keys'
            )
        ],
        responses={
            200: openapi.Response(description="Successful response"),
            400: openapi.Response(description="Bad request"),
        }
    )
    def get(self, request):
        return self.getdeptwisewipdata(request)

    def post(self, request):
        return self.getdeptwisewipdata(request, method='PUT')

    def getdeptwisewipdata(self,request,method='GET'):
        try:
            if method == 'GET':
                order_keys = request.GET.getlist('ok')
            elif request.POST:
                order_keys = request.POST.get('ok')
            else:
                order_keys = request.data
                
            if not order_keys:
                return api_response('There order keys cannot be null',status_code=status.HTTP_500_INTERNAL_SERVER_ERROR)
            order_data = OverallBMReport.objects.filter(order_key__in = order_keys).values('order_key','allocated_qty','line_id')
            logger.info('Fetched order data')

            order_qty_map = {data['order_key'] : data for data in order_data}
            order_wip = Order_WIPDetails.objects.filter(order__in = order_keys).values('dept','item_code','order','wip_on_hand','mfg_balance','entered_on','exited_on','dept__dept_name')
            logger.info('Fetched order wip data')

            logger.info('Fetched dept to next dept mapping data')

            dept_wise_wip = {}
            for data in order_wip:
                order_dt = order_qty_map.get(data['order'],{})
                if data['order'] not in dept_wise_wip:
                    dept_wise_wip[data['order']] = {}
                if 'total_qty' not in dept_wise_wip[data['order']]:
                    dept_wise_wip[data['order']]['tq'] = order_dt.get('allocated_qty',0)
                    dept_wise_wip[data['order']]['li'] = order_dt.get('line_id',None)
                if data['dept__dept_name'] not in dept_wise_wip[data['order']]:
                    dept_wise_wip[data['order']][data['dept__dept_name']] = {
                        'woh' : 0,
                        'mfg' : 0,
                        'int' : 0,
                        'out' : 0
                    }
                dept_wise_wip[data['order']][data['dept__dept_name']]['int'] = data['entered_on']
                dept_wise_wip[data['order']][data['dept__dept_name']]['out'] = data['exited_on']
                dept_wise_wip[data['order']][data['dept__dept_name']]['woh'] += data['wip_on_hand']
                dept_wise_wip[data['order']][data['dept__dept_name']]['mfg'] += data['mfg_balance']

            logger.info('Assigned the out date to the parent dept of order')

            return api_response(data=dept_wise_wip,msg='dept wise wip has been fetched',status_code=status.HTTP_200_OK)
        except Exception as ex:
            logger.info(f'An Exception has occured in getting dept wise wip due to {str(ex)}')
            return api_response(msg=f'An Exception has occured in getting dept wise wip due to {str(ex)}',status_code=status.HTTP_400_BAD_REQUEST)

class UpdateBMReportRemarksView(APIView):
    @swagger_auto_schema(
        operation_description='add the remark for data',
        request_body=openapi.Schema(
            type=openapi.TYPE_ARRAY,
            items=openapi.Schema(
                type=openapi.TYPE_OBJECT,
                properties={
                    'ok' : openapi.Schema(type=openapi.TYPE_STRING,description='order key'),
                    'dept' : openapi.Schema(type=openapi.TYPE_INTEGER,description='dept id'),
                    'rm' : openapi.Schema(type=openapi.TYPE_STRING,description='remark'),
                    'user' : openapi.Schema(type=openapi.TYPE_STRING,description='user who added remark')
                }
            )
        ),
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No data Found"),
            400: openapi.Response(description="Bad Request"),
        }    
    )
    def post(self,request):
        try:
            remarks = request.data.get('data')
            order_keys = [data['ok'] for data in remarks]
            dept_ids = [data['dept'] for data in remarks]
            orders = OrderData.objects.filter(order_key__in = order_keys)
            logger.info('Fetched the order data instances')

            depts = DeptMaster.objects.filter(dept_id__in = dept_ids)
            logger.info('Fetched the dept data instances')         

            depts_map = {dept.dept_id : dept for dept in depts}
            orders_map = {order.order_key : order for order in orders}

            remarks_to_be_created = []
            for remark in remarks:
                order_key = remark['ok']
                dept = remark['dept']
                remark_str = remark['rm']
                user = remark['user']
                
                remarks_to_be_created.append(
                        BMReportRemarks(
                            order = orders_map.get(order_key,{}),
                            dept = depts_map.get(dept,{}),
                            remark = remark_str,
                            added_on = datetime.now(),
                            added_by = user
                        )
                    )
            with transaction.atomic():
                if remarks_to_be_created:
                    BMReportRemarks.objects.bulk_create(remarks_to_be_created)
            return api_response(msg='The remarks for the orders has been saved successfully',status_code=status.HTTP_200_OK)
        except Exception as ex:
            logger.info(f'An Exception has occured while saving remarks due to {str(ex)}')
            return api_response(msg=f'An Exception has occured while saving remarks due to {str(ex)} in update bm report remarks',status_code=status.HTTP_400_BAD_REQUEST)


class GetFullKitAssignmentDataWithGraphView(APIView):
    @swagger_auto_schema(
        manual_parameters=[
            openapi.Parameter(
                'is_fullkit',
                openapi.IN_QUERY,
                description="Pass boolean value True or False for full kit",
                type=openapi.TYPE_BOOLEAN,
            ),
            openapi.Parameter(
                'load_data_after_simulation',
                openapi.IN_QUERY,
                description="Pass boolean value True or False to get value for full kits available column",
                type=openapi.TYPE_BOOLEAN,
            ),
            openapi.Parameter(
                'load_graph_data',
                openapi.IN_QUERY,
                description="Pass boolean value True or False to load graph related values",
                type=openapi.TYPE_BOOLEAN,
            ),
            openapi.Parameter(
                'export', 
                openapi.IN_QUERY, 
                type=openapi.TYPE_INTEGER, 
                description='Excel export parameters'
            ), 
            openapi.Parameter(
                'report_name', 
                openapi.IN_QUERY, 
                type=openapi.TYPE_STRING, 
                description='report name parameter'
            ),
        ],
        responses={200: 'Success', 404: 'Not Found'}
    )
    def get(self,request):
        return self.getFullkitAssignmentData(request)
    
    def put(self,request):
        return self.getFullkitAssignmentData(request,method = 'PUT')

    def getFullkitAssignmentData(self, request,method = 'GET'):
        try:
            headers = None
            if method == 'PUT':
                data = request.data
                headers = data.get('headers',{}) if data else None
            else:
                data = None 
            export = request.GET.get('export')
            export_param = bool(int(export)) if export else None
            report_name = request.GET.get('report_name')

            is_fullkit = request.GET.get('is_fullkit')
            load_data_after_simulation = request.GET.get('load_data_after_simulation')
            load_graph_data = request.GET.get('load_graph_data')
            filter_data = request.data
            
            if is_fullkit is None and load_data_after_simulation is None:
                logger.error("is_fullkit and load_data_after_simulation parameters are required")
                return api_response({"error": "is_fullkit and load_data_after_simulation parameters are required"}, status=status.HTTP_400_BAD_REQUEST)
            
            # Convert input params to a booleanitem , total_qty, color and due due from 
            is_fullkit = is_fullkit.lower() in ['true', '1', 'yes']
            load_data_after_simulation = load_data_after_simulation.lower() in ['true', '1', 'yes']
            load_graph_data = load_graph_data.lower() in ['true', '1', 'yes', 'false']
            
            excluded_orders = ExcludedOrders.objects.values('line_item','order_id')
            excluded_order_ids = [data['order_id'] for data in excluded_orders]
            exluded_line_ids = [data['line_item'] for data in excluded_orders]
            product_permissions,location_permissions,is_admin = GetUserDetails(filter_data)
            logger.info('Permission data is fetched from the payload')
            # Fetch necessary fields using only
            orders = OrderData.objects.exclude(order_id__in = excluded_order_ids,line_id__in = exluded_line_ids).filter(is_rm_released=False,route__isnull = False).only('order_id', 'line_id').values('order_id', 'line_id', 'item',
             'total_qty', 'color', 'due_date','route',
             'route__route_name',
             'order_entry_date','plant','plant__plant_name','order_key','customer__cust_code','customer__cust_name',
             'dept__dept_id','vf_order_type','order_value','ccr__ccr_id','item__item_description','item__item_code', 'item__item_type__item_type_id'
            )
            logger.info('Fetched Orders data records')
            orders = DataPermissionFilterForOrderData(orders,product_permissions,location_permissions,is_admin)
            logger.info('Filtered the order data based on the permissions of the user')

            orders = filter_order_data_by_params(orders,filter_data)

            # Create a dictionary for quick lookups
            orders_dict = {(order['order_id'], order['line_id']): order for order in orders}

            # Fetch item descriptions from ItemMaster based on item codes from orders
            all_item_codes = set(order['item'] for order in orders)
            sku_descriptions = {sku['item_code']: sku['item_description'] for sku in ItemMaster.objects.filter(item_code__in=all_item_codes).values('item_code', 'item_description')}
            logger.info("Fetched SKU descriptions from ItemMaster")

            # Call the common function to fetch leaf nodes (RM present at leaf node)
            leaf_item_codes = fetch_leaf_nodes()

            order_id_list = [order['order_id'] for order in orders]
            line_id_list = [order['line_id'] for order in orders]

            # Dictionary to store cumulative data
            cumulative_data = defaultdict(lambda: {'cum_ord_qty': 0, 'cum_rem_qty': 0,'stock_on_hand': 0,'stock_in_qc':0,'stock_in_transit':0})

            # Process in batches
            batch_size = 1000
            total_orders = len(order_id_list)
            allocation_pairs = set()

            with transaction.atomic():
                for start in range(0, total_orders, batch_size):
                    end = start + batch_size
                    batchwise_allocations = BatchwiseProductionComponentAllocation.objects.filter(
                        order_id__in=order_id_list[start:end],
                        line_item__in=line_id_list[start:end],
                        item_code__in=leaf_item_codes
                    ).only('order_id', 'line_item', 'item_code','order_qty', 'order_remaining', 'stock_on_hand', 'stock_in_qc', 'stock_in_transit').values('order_id', 'line_item', 'item_code', 'order_qty', 'order_remaining', 'stock_on_hand', 'stock_in_qc', 'stock_in_transit')
    
                    for allocation in batchwise_allocations:
                        key = (allocation['order_id'], allocation['line_item'])
                        cumulative_data[key]['cum_ord_qty'] += allocation['order_qty']
                        cumulative_data[key]['cum_rem_qty'] += allocation['order_remaining']
                        cumulative_data[key]['stock_on_hand'] += allocation.get('stock_on_hand', 0)
                        cumulative_data[key]['stock_in_qc'] += allocation.get('stock_in_qc', 0)
                        cumulative_data[key]['stock_in_transit'] += allocation.get('stock_in_transit', 0)
                        allocation_pairs.add((allocation['order_id'], allocation['line_item']))

            logger.info("Fetched Batchwise Component Allocations data")

            # Fetch data from BatchwiseProductionOrderAllocation based on the pairs from batchwise_allocations
            filter_conditions = Q()
            for order_id, line_item in allocation_pairs:
                filter_conditions |= Q(order_id=order_id, line_item=line_item)

            order_allocation_data = BatchwiseProductionOrderAllocation.objects.filter(
                filter_conditions
            ).only('order_id', 'line_item', 'order_remaining').values('order_id', 'line_item', 'order_remaining')

            logger.info('Fetched batchwise production order data')

            bom_requirement_data = CalculateProductionBOMRequirement.objects.filter(
                filter_conditions
            ).only('order_id', 'line_item', 'component_requirement','component_item_code').values('order_id', 'line_item', 'component_requirement','component_item_code')

            logger.info('Fetched calculate production BOM requirement data')

            # Calculate batch size
            batch_size_data = get_item_batchsize(all_item_codes)

            logger.info('Calculated batch size based on orderid and line item')

            # Calculate kit status
            griddata  = []
            added_combinations = set()
            for (order_id, line_item), data in cumulative_data.items():
                if (order_id, line_item) in added_combinations:
                    continue  # Skip if combination already added

                cum_ord_qty = data['cum_ord_qty']
                cum_rem_qty = data['cum_rem_qty']
                allocation = data['stock_on_hand'] + data['stock_in_qc'] + data['stock_in_transit']
                
                if cum_ord_qty == cum_rem_qty:
                    kit_status = "NK"
                elif cum_rem_qty == 0:
                    kit_status = "FK"
                else:
                    kit_status = "PK"
                order_info = orders_dict.get((order_id, line_item), {})

                allocation = Decimal(allocation)  
                cum_ord_qty = Decimal(cum_ord_qty)  

                if cum_ord_qty == 0: 
                    kits_before_simulation = 0  
                else:
                    kits_before_simulation = round(order_info.get('total_qty') * (allocation / cum_ord_qty), 0)
                
                if kits_before_simulation <=0 :
                    continue
                item_description = sku_descriptions.get(order_info.get('item'), "Description not found")
                item_code = order_info.get('item')
                batch_size = batch_size_data.get((item_code), 1)
                griddata.append({
                    'on': order_id,
                    'li': line_item,
                    'ks': kit_status,
                    'ic': order_info.get('item'),
                    'ok' : order_info.get('order_key',None),
                    'plid' : order_info.get('plant'),
                    'pn' : order_info.get('plant__plant_name'),
                    'oq': order_info.get('total_qty'),
                    'cp': order_info.get('color'),
                    'odd': order_info.get('due_date'),
                    'r': order_info.get('route'),
                    'rn': order_info.get('route__route_name'),
                    'id': item_description,
                    'ord': order_info.get('order_entry_date'),
                    'bs': batch_size,
                    'kbs': kits_before_simulation,
                    'fka': kits_before_simulation,
                    'itid': order_info.get('item__item_type__item_type_id')
                })
                added_combinations.add((order_id, line_item))
            griddata.sort(key=lambda x: (x['ks'] != 'FK', x['on'], x['li']))
            # Create a route dictionary based on order_id and line_id to fetch ccr ids
            route_dict = {(data['on'], data['li']): data['r'] for data in griddata}

            # Fetch all ccr_ids grouped by route in one query
            distinct_routes = set(route_dict.values())
            route_ccr_pairs = RouteDetails.objects.filter(route__in=distinct_routes).values('route', 'ccr_id').distinct()

            # Map ccr_ids to their corresponding routes
            ccr_ids_by_route = defaultdict(list)
            for pair in route_ccr_pairs:
                ccr_ids_by_route[pair['route']].append(pair['ccr_id'])

            # Append the corresponding ccr_ids to each object in griddata
            for data in griddata:
                route = route_dict.get((data['on'], data['li']))
                data['ccr_ids'] = ccr_ids_by_route.get(route, []) if route else []

            if load_data_after_simulation is not None:
                if load_data_after_simulation:
                    batch_size = 1000
                    total_orders = len(order_id_list)
                    simulation_allocation_pairs = set()
                    full_kit_value = {}

                    with transaction.atomic():
                        for start in range(0, total_orders, batch_size):
                            end = start + batch_size
                            batchwise_simulation_alloc = BatchwiseProductionSimulationComponentAllocation.objects.filter(
                                order_id__in=order_id_list[start:end],
                                line_item__in=line_id_list[start:end],
                                item_code__in=leaf_item_codes
                            ).only('order_id', 'line_item', 'item_code', 'stock_on_hand', 'stock_in_qc', 'stock_in_transit','order_qty').values('order_id', 'line_item', 'item_code', 'stock_on_hand', 'stock_in_qc', 'stock_in_transit','order_qty')
                            for simulation_allocation in batchwise_simulation_alloc:
                                key = (simulation_allocation['order_id'], simulation_allocation['line_item'])
                                if key not in full_kit_value:
                                    full_kit_value[key] = {'stock_on_hand': 0, 'stock_in_qc': 0, 'stock_in_transit': 0,'order_qty' : 0}
                                full_kit_value[key]['stock_on_hand'] += simulation_allocation.get('stock_on_hand', 0)
                                full_kit_value[key]['stock_in_qc'] += simulation_allocation.get('stock_in_qc', 0)
                                full_kit_value[key]['stock_in_transit'] += simulation_allocation.get('stock_in_transit', 0)
                                full_kit_value[key]['order_qty'] += simulation_allocation.get('order_qty', 0)
                                simulation_allocation_pairs.add((simulation_allocation['order_id'], simulation_allocation['line_item']))
                    # Calculate full kits availability
                    calculated_full_kit_data = {}
                    for (order_id, line_item), data in full_kit_value.items():
                        order_remaining = next((item['order_remaining'] for item in order_allocation_data if item['order_id'] == order_id and item['line_item'] == line_item), 0)
                        total_allocation = data['stock_on_hand'] + data['stock_in_qc'] + data['stock_in_transit']
                        order_qty = data['order_qty']

                        if order_qty > 0:
                            calculated_value = (order_remaining  * (total_allocation/order_qty))
                            calculated_full_kit_data[(order_id, line_item)] = calculated_value
                        else:
                            calculated_full_kit_data[(order_id, line_item)] = 0

                    for kit in griddata:
                        key = (kit['on'], kit['li'])
                        
                        if key in calculated_full_kit_data:
                            full_kit_calculated = round(calculated_full_kit_data[key],0)
                            if full_kit_calculated == kit['oq']:
                                kit['ks'] = "FK"
                                kit['fka'] = full_kit_calculated

                logger.info('Fetched full kits available data based on Production Simulation table')

            if is_fullkit is not None:
                if is_fullkit:
                    griddata  = [kit for kit in griddata if kit['ks'] == 'FK']

            #Fetch graph related details
            graphdata = {'underloaded': [], 'overloaded': [], 'balanced': []}
            if load_graph_data is not None:
                if load_graph_data:
                    # Extract all unique routes from griddata 
                    unique_routes = list({kit['r'] for kit in griddata})

                    # Fetch unique ccr_id from RouteDetails
                    route_details = RouteDetails.objects.filter(route__in=unique_routes).values('ccr_id', 'route').distinct()
                    unique_ccr_ids = [data['ccr_id'] for data in route_details]
                    ccr_route_map = {data['ccr_id'] : data['route'] for data in route_details}
                    
                    # Fetch records from CCRMaster based on unique ccr_id
                    ccr_master_data = CCRMaster.objects.filter(ccr_id__in=unique_ccr_ids).values('ccr_id', 'cumulative_wip_limit', 'ccr_name', 'working_hours_per_day')
                    ccr_data_dict = {ccr['ccr_id']: {'ccr_id': ccr['ccr_id'],'cumulative_wip_limit': ccr['cumulative_wip_limit'], 'ccr_name': ccr['ccr_name'], 'working_hours_per_day': ccr['working_hours_per_day'],'route' : ccr_route_map.get(ccr['ccr_id'],None)} for ccr in ccr_master_data}

                    # Fetch stpl_in_days from FOL_Data based on unique ccr_id
                    fol_data = FOL_Data.objects.filter(ccr_id__in=unique_ccr_ids).values('ccr_id', 'stpl_in_days')
                    for fol in fol_data:
                        if fol['ccr_id'] in ccr_data_dict:
                            ccr_data_dict[fol['ccr_id']]['stpl_in_days'] = fol['stpl_in_days']

                    # Fetch touch_time_in_mins from CCRItemTypeMapping based on unique ccr_id
                    ccr_item_type_data = CCRItemTypeMapping.objects.filter(ccr_id__in=unique_ccr_ids).values('ccr_id', 'touch_time_in_mins')
                    for ccr_item_data in ccr_item_type_data:
                        if ccr_item_data['ccr_id'] in ccr_data_dict:
                            ccr_data_dict[ccr_item_data['ccr_id']]['touch_time_in_mins'] = ccr_item_data['touch_time_in_mins']

                    # Calculate quantity per day for each ccr_id
                    for ccr_id, ccr_data in ccr_data_dict.items():
                        working_hours_per_day = ccr_data.get('working_hours_per_day', 0)
                        touch_time_in_mins = ccr_data.get('touch_time_in_mins', 1)  # Default to 1 to avoid division by zero
                        ccr_data['quantity_per_day'] = (working_hours_per_day * 60) / touch_time_in_mins

                    # Fetch all route-ccr_id mappings in a single query
                    route_ccr_mapping = RouteDetails.objects.values_list('route', 'ccr_id')
                    route_ccr_dict = defaultdict(set)

                    # Populate route_ccr_dict with route-ccr_id mappings
                    for route, ccr_id in route_ccr_mapping:
                        route_ccr_dict[route].add(ccr_id)

                    # Initialize a dictionary to store total quantities for each ccr_id
                    # ccr_total_qty = defaultdict(int)

                    # # Set to track processed (route, ccr_id) combinations
                    # processed_combinations = set()

                    # for kit in griddata:
                    #     route = kit['r']
                    #     total_qty = kit['oq']
                        
                    #     # Fetch all ccr_ids associated with the current route from the pre-fetched dictionary
                    #     ccr_ids = route_ccr_dict.get(route, [])
                        
                    #     for ccr_id in ccr_ids:
                    #         # combination = (route, ccr_id)
                    #         # Only process the combination if it has not been processed before
                    #         # if combination not in processed_combinations:
                    #             ccr_total_qty[ccr_id] += total_qty
                    #             # processed_combinations.add(combination)

                    # # Add total quantity to ccr_data_dict and calculate allowed_full_kits
                    # for ccr_id, total_qty in ccr_total_qty.items():
                    #     if ccr_id in ccr_data_dict:
                    #         # Add total quantity to ccr_data_dict
                    #         ccr_data_dict[ccr_id]['total_qty'] = total_qty
                            
                    #         # Calculate allowed_full_kits
                    #         quantity_per_day = ccr_data_dict.get(ccr_id, {}).get('quantity_per_day', 1)  # Default to 1 to avoid division by zero
                    #         allowed_full_kits = total_qty / quantity_per_day
                    #         allowed_full_kits = Decimal(allowed_full_kits).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
                    #         ccr_data_dict[ccr_id]['allowed_full_kits'] = allowed_full_kits

                    order_keys = [kit['ok'] for kit in griddata]
                    ccr_order_loads = (
                        LineCCRDetails.objects
                        .filter(order__in=order_keys)
                        .values('ccr_id')
                        .annotate(total_load=Sum('order_load'))
                    )

                    ccr_order_load = {row['ccr_id']: row['total_load'] or 0 for row in ccr_order_loads}

                    # Add total order_load to ccr_order_load and calculate allowed_full_kits
                    for ccr_id, total_load in ccr_order_load.items():
                        if ccr_id in ccr_data_dict:
                            # Add total_load to ccr_data_dict
                            ccr_data_dict[ccr_id]['allowed_full_kits'] = total_load

                    # Remove keys from ccr_data_dict
                    for ccr_id in ccr_data_dict:
                        ccr_data_dict[ccr_id].pop('touch_time_in_mins', None)
                        ccr_data_dict[ccr_id].pop('working_hours_per_day', None)
                        ccr_data_dict[ccr_id].pop('quantity_per_day', None)
                        ccr_data_dict[ccr_id].pop('total_qty', None)

                    range_value = DBRSettings.objects.filter(flag='WIPThresholdLimit').values('value')
                    if range_value.exists():
                        range_value_str = range_value.first()['value']
                        range_value = Decimal(range_value_str)

                    # Classify ccr_data_dict objects into categories
                    underloaded = []
                    overloaded = []
                    balanced = []
                    route_load_map = {'ov' : [],'un' : [],'ba' : []}

                    ccr_fol_gap_mapping = get_ccr_fol_gap_mapping()

                    for ccr_id, data in ccr_data_dict.items():
                        allowed_full_kits = data.get('allowed_full_kits', 0)
                        cumulative_wip_limit = data.get('cumulative_wip_limit', 0)
                        stpl_in_days = data.get('stpl_in_days', 0)
                        route = data.get('route',None)
                        data['fol_gap'] = ccr_fol_gap_mapping.get(ccr_id,Decimal('0.00'))


                        if allowed_full_kits == 0:
                            continue 

                        # Calculate the total value
                        total_value = allowed_full_kits + stpl_in_days

                        # Calculate the deviation range based on the percentage of cumulative_wip_limit
                        deviation_range = (range_value / 100) * cumulative_wip_limit
                        lower_limit = cumulative_wip_limit - deviation_range
                        upper_limit = cumulative_wip_limit + deviation_range

                        # Compare total_value with the calculated range
                        if total_value < lower_limit:
                            underloaded.append(data)
                            route_load_map['un'].append(ccr_id)
                        elif total_value > upper_limit:
                            overloaded.append(data)
                            route_load_map['ov'].append(ccr_id) 
                        else:
                            balanced.append(data)
                            route_load_map['ba'].append(ccr_id)
                           
                    
                    graphdata['underloaded'] = underloaded
                    graphdata['overloaded'] = overloaded
                    graphdata['balanced'] = balanced

            for data in griddata:
                ccr_list = data['ccr_ids']
                for ccr in ccr_list:
                    if ccr in route_load_map.get('ov', []):
                        data['ls'] = 'overaloaded'
                        break
                    elif ccr in route_load_map.get('un', []):
                        data['ls'] = 'underloaded'
                        break
                    else:
                        data['ls'] = 'balanced'
                        break
            
            griddata = sorted(griddata, key=lambda x: x['ls'], reverse=True)
            if load_graph_data:
                result = {
                    'griddata': griddata,
                    'graphdata': graphdata
                }
            else:
                result = {
                    'griddata': griddata
                }

            logger.info('Classified kit status into Underloaded, Overloaded, and Balanced categories')
            
            paginator = CustomPagination()
            paginated_response_data = paginator.paginate_queryset(result['griddata'], request)

            if export_param:
                if report_name and headers:
                    return ExcelExportData(result['griddata'],report_name,eReportName.FullKitAssignment.value, headers)
                else:
                    return api_response(msg=f'report name or header is not provided', status_code=status.HTTP_400_BAD_REQUEST)

            if load_graph_data:
                result_paginated = {
                    'griddata': paginated_response_data,
                    'graphdata': result['graphdata']
                }
            else:
                result_paginated = {
                    'griddata': paginated_response_data
                }

            logger.info('Fetched Full kit Assignment data successfully')
            return paginator.get_paginated_response(result_paginated, msg='Fetched Full kit Assignment data successfully', status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f'Error occurred: {e}')
            return api_response(msg=f'Error occurred: {e}', status_code=status.HTTP_400_BAD_REQUEST)


class ResetOrderView(APIView):

    @swagger_auto_schema(
        manual_parameters=[
            openapi.Parameter(
                'username',
                openapi.IN_QUERY,
                description="Pass the user name",
                type=openapi.TYPE_STRING,
                
            ),
        ],
        responses={200: 'Success', 404: 'Not Found'}
    )
    def delete(self, request, format=None):
        try:
            username = request.GET.get('username')
            logger.info(f"Received DELETE request with releaseDate: {username}")

            if not username:
                logger.error("releaseDate parameter is required")
                return api_response(error="releaseDate parameter is required", status_code=status.HTTP_400_BAD_REQUEST)
            
            # Delete records in FreeRMStock model
            FreeRMStock.objects.filter(username=username).delete()
            logger.info(f"Deleted records from FreeRMStock for username: {username}")

            # Delete records in ExcludedOrders model
            ExcludedOrders.objects.filter(username=username).delete()
            logger.info(f"Deleted records from ExcludedOrders for username: {username}")

            return api_response(msg='All records deleted successfully', status_code=status.HTTP_200_OK)    
        except Exception as e:
            logger.error(f'Error occurred: {e}')
            return api_response(msg=f'Error occurred: {e}', status_code=status.HTTP_400_BAD_REQUEST)

class ExcludeOrdersForFullkitAssignmentView(APIView):

    @swagger_auto_schema(
        operation_description="Add rm code and its data to free rm stock table",
        request_body = openapi.Schema(
                type=openapi.TYPE_OBJECT,
                properties={
                    'orders': openapi.Schema(
                        type=openapi.TYPE_ARRAY,
                        items=openapi.Schema(
                            type=openapi.TYPE_OBJECT,
                            properties={
                                'on': openapi.Schema(type=openapi.TYPE_STRING, description='Order ID'),
                                'lid': openapi.Schema(type=openapi.TYPE_STRING, description='Line item'),
                            },
                            required=['on', 'lid']
                        )
                    ),
                    'username': openapi.Schema(
                        type=openapi.TYPE_STRING,
                        description='Username'
                    )
                },
                required=['orders', 'username']
            ),

        responses={
            200: openapi.Response(description='All records added/updated successfully'),
            400: openapi.Response(description='Records were not found')
        }
    )
    def post(self, request, *args, **kwargs):

        try:
            # Call the common function to fetch leaf nodes
            data = request.data
            leaf_item_codes = fetch_leaf_nodes()

            with transaction.atomic():
                bulk_create_list = []
                bulk_update_list = []
                excluded_orders_list = []

                # Create a queryset for filtering based on the unique constraints
                query = Q()
                for order in data.get('orders'):
                    query |= Q(order_id=order['on'], line_item=order['lid'])

                # Fetch relevant BatchwiseComponentAllocation objects and aggregate in the query
                allocations = BatchwiseComponentAllocation.objects.filter(query, item_code__in=leaf_item_codes).values(
                    'item_code','order_id', 'line_item'
                ).annotate(
                    total_stock_on_hand=Sum('stock_on_hand'),
                    total_stock_in_qc=Sum('stock_in_qc'),
                    total_stock_in_transit=Sum('stock_in_transit')
                )
                logger.info('Fetched records and aggregated the data')

                # Create a dictionary to map allocations based on item_code
                allocations_dict = {}
                for allocation in allocations:
                    item_code = allocation['item_code']
                    username = data.get('username')
                    key = (item_code, username)
                    if key not in allocations_dict:
                        allocations_dict[key] = {
                            'total_stock_on_hand': 0,
                            'total_stock_in_qc': 0,
                            'total_stock_in_transit': 0,
                        }
                    allocations_dict[key]['total_stock_on_hand'] += allocation['total_stock_on_hand']
                    allocations_dict[key]['total_stock_in_qc'] += allocation['total_stock_in_qc']
                    allocations_dict[key]['total_stock_in_transit'] += allocation['total_stock_in_transit']

                    # Add to excluded orders list
                    excluded_orders_list.append(
                        ExcludedOrders(
                            order_id=allocation['order_id'],
                            line_item=allocation['line_item'],
                            username=data.get('username')
                        )
                    )

                # Fetch existing FreeRMStock records to check for updates
                existing_stock_records = FreeRMStock.objects.filter(
                    item_code__in=[item_code for item_code, _ in allocations_dict.keys()],
                    username=username
                )

                existing_stock_dict = {(stock.item_code, stock.username): stock for stock in existing_stock_records}

                for (item_code, username), stock in allocations_dict.items():
                    if (item_code, username) in existing_stock_dict:
                        # Update existing record
                        existing_stock = existing_stock_dict[(item_code, username)]
                        existing_stock.stock_on_hand = stock['total_stock_on_hand']
                        existing_stock.stock_in_qc = stock['total_stock_in_qc']
                        existing_stock.stock_in_transit = stock['total_stock_in_transit']
                        bulk_update_list.append(existing_stock)
                    else:
                        # Create new record
                        bulk_create_list.append(
                            FreeRMStock(
                                item_code=item_code,
                                stock_on_hand=stock['total_stock_on_hand'],
                                stock_in_qc=stock['total_stock_in_qc'],
                                stock_in_transit=stock['total_stock_in_transit'],
                                username=data.get('username')
                            )
                        )

                # Bulk update existing FreeRMStock objects
                FreeRMStock.objects.bulk_update(bulk_update_list, ['stock_on_hand', 'stock_in_qc', 'stock_in_transit'])

                # Bulk create new FreeRMStock objects
                FreeRMStock.objects.bulk_create(bulk_create_list)

                # Bulk create excluded orders
                ExcludedOrders.objects.bulk_create(excluded_orders_list, ignore_conflicts=True)

            logger.info('All records added/updated successfully')
            return api_response(msg='All records added/updated successfully', status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f'Error occurred: {e}')
            return api_response(msg=f'Error occurred: {e}', status_code=status.HTTP_400_BAD_REQUEST)
 

class STPLandFullkitInDaysView(APIView):
    pagination_class = CustomPagination
    @swagger_auto_schema(
        operation_description='Get order balance screen data for orders',
        manual_parameters=[
            openapi.Parameter('graphflag',openapi.IN_QUERY,description='Flag for fetching graph data',type=openapi.TYPE_INTEGER),
            openapi.Parameter('export', openapi.IN_QUERY, type=openapi.TYPE_INTEGER, description='Excel export parameters'), 
            openapi.Parameter('report_name', openapi.IN_QUERY, type=openapi.TYPE_STRING, description='report name parameter'),
        ],
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )
    def get(self, request):
        return self.getSTPLandFullkitData(request)

    def put(self, request):
        return self.getSTPLandFullkitData(request,method = 'PUT')

    def getSTPLandFullkitData(self,request,method = 'GET'):
        try:
            graphflag =request.GET.get('graphflag')
            graph_data_param = bool(int(graphflag)) if graphflag is not None else False
            result = ''
            filter_data = request.data
            export = request.GET.get('export')
            report_name = request.GET.get('report_name')
            export_param = bool(int(export)) if export is not None else False
            headers =  filter_data.get('headers',{})
            product_permissions,location_permissions,is_admin = GetUserDetails(filter_data)
            logger.info('Permission data is fetched from the payload')

            # Fetch order (fg) data
            orders = OrderData.objects.filter(is_rm_released = True).values('order_id', 'vf_order_type', 'line_id', 'item_id', 'item__item_description', 
                'total_qty', 'pending_qty', 'is_rm_released', 'plant__plant_name', 'dept__dept_name','item__item_code','dept__dept_id','customer__cust_code','customer__cust_name',
                'ccr__ccr_group__ccr_group_name', 'ccr__ccr_name', 'ccr__ccr_id', 'ccr__working_hours_per_day','vf_order_type', 'order_value'
            ).annotate(
                    in_batchwise_allocation=Exists(
                        BatchwiseComponentAllocation.objects.filter(
                            order_id=OuterRef('order_id'),
                            line_item=OuterRef('line_id')
                        )
                    )
                ).order_by('-in_batchwise_allocation', 'order_id').distinct()
            logger.info("Order data fetched successfully")
            orders = DataPermissionFilterForOrderData(orders,product_permissions,location_permissions,is_admin)
            logger.info('Filtered the order data based on the permissions of the user')

            orders = filter_order_data_by_params(orders,filter_data)

            # Fetch FOL data for all CCRs (collecting additional attributes for fullkit list)
            ccr_ids = [order['ccr__ccr_id'] for order in orders]
            ccr_fol_data = FOL_Data.objects.filter(ccr_id__in=ccr_ids).prefetch_related('ccr').values('ccr__ccr_id', 'ccr__ccr_name',
                 'ccr__cumulative_wip_limit', 'stpl_in_days', 'fol_in_days')
            logger.info("stpl with limits fetched successfully")  

            stpl = []
            for fol_data in ccr_fol_data:
                stpl.append({
                    'ccr_n': fol_data['ccr__ccr_name'],
                    'limit': fol_data['ccr__cumulative_wip_limit'],
                    'r_wip': fol_data['stpl_in_days']
                })
            logger.info("stpl with limits structured in list successfully")

            # Fetch batchwise component data for level 0
            order_ids = [order['order_id'] for order in orders]
            fg_data = BatchwiseProductionOrderAllocation.objects.filter(order_id__in = order_ids).values(
                'order_id','line_item','item_code').annotate(available_fg=F('stock_on_hand') + F('stock_in_qc') + F('stock_in_transit'))
            logger.info("batchwise component fetched successfully")
            fg_details = {(data['order_id'],data['line_item'],data['item_code']) : data for data in fg_data}

            # Fetch batchwise component data for level1 to level n
            rm_data = BatchwiseProductionComponentAllocation.objects.filter(order_id__in = order_ids).values(
                'order_id','line_item','item_code', 'order_remaining', 'bom_level').annotate(available_rm=F('stock_on_hand') + F('stock_in_qc') + F('stock_in_transit'), 
                required_rm = F('order_qty'), wip = F('stock_in_qc') + F('stock_in_transit'))
            logger.info("batchwise component fetched successfully")

            grid_orders = {}
            for order in orders:
                okey = (order['order_id'], order['line_id'], order['item_id'])
                if okey not in grid_orders:
                    grid_orders[okey] = []
                grid_orders[okey].append({
                    'oid': order['order_id'],
                    'lid': order['line_id'],
                    'ic': order['item_id'],
                    'req': order['total_qty'],
                    'plnt': order['plant__plant_name'],
                    'cg': order['ccr__ccr_group__ccr_group_name'],
                    'dept': order['dept__dept_name'],
                    'ccr': order['ccr__ccr_name'],
                    'stk': '',
                    'rwip': 0,
                    'gap': '',
                    'un_fk': 0,
                    'is_rm': order['is_rm_released'],
                    'whrs': order['ccr__working_hours_per_day'],
                    'pqty': order['pending_qty'],
                    'rm_dtls':[]
                })
            logger.info("grid orders fetched and formed successfully")

            wip_dtls = CCRUtilizationHistory.objects.filter(ccr__in = ccr_ids).values('ccr__ccr_name', 'wip_released_days')

            for key, order_values in grid_orders.items():
                for wip in wip_dtls:
                    if order_values[0]['ccr'] == wip['ccr__ccr_name']:
                        order_values[0]['rwip'] = wip['wip_released_days']
            logger.info("wip details fetched successfully")

            rm_dtls = {}
            # collecting rm which belongs to specific order
            for rm in rm_data:
                okey = (rm['order_id'],rm['line_item'])
                if okey not in rm_dtls:
                    rm_dtls[okey] = []
                rm_dtls[okey].append({
                        'rc': rm['item_code'],
                        'req': rm['required_rm'], 
                        'stk': rm['available_rm'], 
                        'wip': rm['wip'],
                        'gap': rm['required_rm'] - rm['available_rm'],
                        'lvl': rm['bom_level'],
                        'or': rm['order_remaining']
                })
            logger.info("rm details fetched successfully")

            for okey in grid_orders:
                if okey in fg_details:
                    grid_orders[okey][0]['stk'] = fg_details[okey]['available_fg']
                    grid_orders[okey][0]['gap'] = grid_orders[okey][0]['req'] - fg_details[okey]['available_fg']
                okey_for_rm = okey[:-1]
                if okey_for_rm in rm_dtls :
                    grid_orders[okey][0]['rm_dtls'].append(rm_dtls[okey_for_rm])

            tt_details_of_ccr = CCRItemTypeMapping.objects.filter(ccr__in = ccr_ids).values('ccr', 'ccr__ccr_name', 'item_type', 'touch_time_in_mins')

            orderwise_fullkit_in_days = {}
            for key, order_values in grid_orders.items():
                for ccr in tt_details_of_ccr:
                    if order_values[0]['ccr'] == ccr['ccr__ccr_name']:
                        ord_rem_sum = sum(item['or'] for sublist in grid_orders[key][0]['rm_dtls'] for item in sublist if item.get('or'))
                        if ord_rem_sum == 0 and grid_orders[key][0]['is_rm']:
                            if order_values[0]['whrs'] != 0 and order_values[0]['whrs']:
                                ccr_capacity = (ccr['touch_time_in_mins'] * 60) / order_values[0]['whrs']
                                if ccr_capacity and ccr_capacity > 0:
                                    fullkit_in_days = order_values[0]['pqty']/ccr_capacity
                            if ccr['ccr__ccr_name'] not in orderwise_fullkit_in_days:
                                orderwise_fullkit_in_days[ccr['ccr__ccr_name']] = []
                                orderwise_fullkit_in_days[ccr['ccr__ccr_name']].append({
                                    'ccr_n': ccr['ccr__ccr_name'],
                                    'days': round(fullkit_in_days,2)
                                })
                        elif ord_rem_sum == 0 and not grid_orders[key][0]['is_rm']:
                            if order_values[0]['whrs'] != 0 and order_values[0]['whrs']:
                                ccr_capacity = (ccr['touch_time_in_mins'] * 60) / order_values[0]['whrs']
                                if ccr_capacity and ccr_capacity > 0:
                                    fullkit_in_days = order_values[0]['pqty']/ccr_capacity
                                    fullkit_in_days = round(fullkit_in_days, 2)
                            grid_orders[key][0]['un_fk'] = fullkit_in_days
            logger.info("graph data fetched successfully")

            for key,value in grid_orders.items():
                if value[0]['whrs']:
                    del value[0]['whrs']
                if value[0]['pqty']:
                    del value[0]['pqty']
                if value[0]['is_rm']:
                    del value[0]['is_rm']
                if value[0]['rm_dtls']:
                    del value[0]['rm_dtls']

            orderwise_fullkit_in_days_list = []
            for key, values in orderwise_fullkit_in_days.items():
                for value in values:
                    orderwise_fullkit_in_days_list.append(value)
            sorted_orderwise_fullkit_in_days_list = sorted(orderwise_fullkit_in_days_list, key=lambda x: x['days'])

            if graph_data_param:
                result = {
                    'stpl': stpl,
                    'fk':sorted_orderwise_fullkit_in_days_list
                }
                return api_response(data = result,msg='Data fetched successfully',status_code=status.HTTP_200_OK)

            grid_orders_list = []
            for key, values in grid_orders.items():
                for value in values:
                    grid_orders_list.append(value)
            if export_param  and (not graph_data_param):
                return ExcelExportData(grid_orders_list, report_name , eReportName.STPLAndFullKits.value, headers)
            paginator = CustomPagination()
            paginated_response_data = paginator.paginate_queryset(grid_orders_list, request)

            logger.info("Returning the paginated response")
            return paginator.get_paginated_response(paginated_response_data, msg="Data fetched successfully", status_code=status.HTTP_200_OK)

        except Exception as e:
            logger.info(f'An Exception has occurred in the stpl and fullkit in days of {str(e)}')
            return api_response(msg=f'An Exception has occurred in the stpl and fullkit in days because of {str(e)}',status_code=status.HTTP_400_BAD_REQUEST)

class UpdateFOLandSTPL(APIView):
    @swagger_auto_schema(
        operation_description='update the STPL and FOL',
        request_body=openapi.Schema(
                type=openapi.TYPE_OBJECT,
                properties={
                    'ok' : openapi.Schema(
                        type=openapi.TYPE_ARRAY,
                        items=openapi.Schema(
                            type=openapi.TYPE_STRING
                        ),
                        description='order keys'
                    )
                }
        ),
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No data Found"),
            400: openapi.Response(description="Bad Request"),
        }
       
    )
    def put(self,request):
        try:
            # FOL data
            fol_data_instance = FOL_Data.objects.all()
            logger.info('Fetched FOL Data')
           
            #get ccr ids from FOL Data
            ccr_ids = [data.ccr for data in fol_data_instance]
            logger.info('collected ccr ids from FOL data')
 
            #Get today's date
            todays_date = date.today()
            logger.info('todays date from date.today()')
            # Daily working calender data
            working_details = DailyWorkingCalendar.objects.filter(ccr__in = ccr_ids,working_date__gte=todays_date).values('lno','ccr','plant','working_date').order_by('working_date')
            logger.info('Fetched daily working data for the CCRs')
 
            #create ccrId - WorkingDate map
            ccr_next_working_date_map = {}
            for data in working_details:
                    working_key = data['ccr']
                    working_date = data['working_date']
                    if working_key not in ccr_next_working_date_map or working_date < ccr_next_working_date_map[working_key]['wd']:
                        ccr_next_working_date_map[working_key] = {
                            'lno' : data['lno'],
                            'wd' : working_date
                        }
            # CCR master data
            ccr_details = CCRMaster.objects.annotate(capacity =F('working_hours_per_day')*60).values('ccr_id','plant','capacity','fol_horizon')
            logger.info('Fetched ccr master data and capacity based on working hours per day of each CCR')

            #create dict of ccrId - CCr_details
            ccr_details_mapping = {data['ccr_id'] : data for data in ccr_details}
            ccr_fol_data = {}
            for data in ccr_details:
                ccr_key = data['ccr_id']
                next_wd_lno = ccr_next_working_date_map.get(ccr_key,{})
                if ccr_key not in ccr_fol_data:
                    horizon_date_qs = working_details.filter(lno = (data['fol_horizon']  + next_wd_lno.get('lno',0))).values('working_date')
                    horizon_date = horizon_date_qs[0]['working_date'] if horizon_date_qs else next_wd_lno.get('wd',date.today())
                    ccr_fol_data[ccr_key] = {
                        'fhd' : horizon_date ,
                        'wd' : next_wd_lno.get('wd',None),
                        'cdI' : next_wd_lno.get('lno') if next_wd_lno.get('lno') else 0,
                        'mtofol' : 0,
                        'mtostpl' : 0,
                        'mtafol': 0 ,
                        'mtastpl' : 0
                    }
            # Order data both MTO and MTA orders is fetched here
            scheduled_Orders = OrderData.objects.filter(is_line_finished = False).values('order_key','bpp','order_id','line_id','plant','ccr','due_date','is_rm_released','vf_order_type','actual_released_date')
            logger.info('Fetched order data for both MTO and MTA orders')
 
            # Line CCR details for all orders
            line_ccr_details = LineCCRDetails.objects.filter(ccr__isnull = False).values('order','ccr','pending_ccr_qty','order_load')
            logger.info('Fetched the Line ccr details for the orders')

            # MTO order for FOL and STPL
            mto_scheduled_order_data = scheduled_Orders.filter(vf_order_type = 'MTO', due_date__isnull = False)
            logger.info('Filtered MTO order data from Scheduled orders')
            mto_scheduled_order_keys = [data['order_key'] for data in mto_scheduled_order_data]           
            # line ccr details for mto order
            mto_scheduled_orders_line_ccr_details = line_ccr_details.filter(order__in = mto_scheduled_order_keys)
            # order buffer for mto orders
            order_buffer_mapping = OrderBufferMapping.objects.filter(order__in = mto_scheduled_order_keys).values('order','buffer__buffer_type__buffer_type','buffer_date')
            logger.info('Fetched the order buffer data for production buffer date')
 
            #create map for order-ProdBuffDate
            order_buffer_date_map = {}
            for data in order_buffer_mapping:
                order = data['order']
                buffer_type = data['buffer__buffer_type__buffer_type'].lower()
                if 'prod' in buffer_type:
                    if order not in order_buffer_date_map:
                        order_buffer_date_map[order] = data['buffer_date']
           
            # max fol horizon for mto orders - get orderwise max FOL horizon date
            # from multiple ccrs in route get max FOL horizon date by comparing FOlHOrizon date of each ccr in route
            orderwise_mfhd = defaultdict(lambda: {'mfhd': None, 'pbd': None})
            for data in mto_scheduled_orders_line_ccr_details:
                order = data['order']
                ccr = data['ccr']
                fol_data = ccr_fol_data.get(ccr, {})
                prod_buffer_date = order_buffer_date_map.get(order, 0)
                if orderwise_mfhd[order]['pbd'] is None and prod_buffer_date :
                    orderwise_mfhd[order]['pbd'] = prod_buffer_date
                mfhd = orderwise_mfhd[order]['mfhd'] if orderwise_mfhd[order]['mfhd'] else None
                fhd = fol_data.get('fhd', None)
                if mfhd and fhd:
                    max_fol_horizon_date = max(mfhd, fhd)
                elif fhd and not mfhd:
                    max_fol_horizon_date = fhd
                else:
                    max_fol_horizon_date = mfhd
                
                orderwise_mfhd[order]['mfhd'] = max_fol_horizon_date

            # MTO orders to be considered for FOL - orders whose release date is within Fol Horizon are to be considered for FOL calculations
            mto_orders_to_be_considered_for_FOL = []
            for key,value in orderwise_mfhd.items():
                if value['mfhd'] and value['pbd']:
                    if value['mfhd'] >= value['pbd']:
                        mto_orders_to_be_considered_for_FOL.append(key)
            # line ccr for filtered MTO FOL orders
            filtered_line_ccr_data = mto_scheduled_orders_line_ccr_details.filter(order__in = mto_orders_to_be_considered_for_FOL)
            ccr_order_loads = filtered_line_ccr_data.values('ccr').annotate(total_order_load=Coalesce(Sum('order_load'),Value(0), output_field=DecimalField())).order_by('ccr')
            # FOL data for MTO
            mto_fol_in_days = {}
            for data in ccr_order_loads:
                if data['ccr'] not in mto_fol_in_days:
                    ccr_detail = ccr_details_mapping.get(data['ccr'],{})
                    capacity = ccr_detail.get('capacity',0)
                    mto_fol_in_days[data['ccr']] = (data['total_order_load'] / capacity) if capacity>0 else data['total_order_load']
                    # else data['total_order_load'] is not done in script but here its done to handle error on UI
            # orders for MTO STPL
            mto_order_for_stpl = mto_scheduled_order_data.filter(is_rm_released = True, actual_released_date__lte = todays_date)
            mto_stpl_order_keys = [data['order_key'] for data in mto_order_for_stpl]
            stpl_mto_orders_to_be_considered = []
            
            for keys in mto_stpl_order_keys:
                stpl_mto_orders_to_be_considered.append(keys)
            # line ccr details for MTO STPL
            mto_stpl_filter_line_ccr_data = mto_scheduled_orders_line_ccr_details.filter(order__in = stpl_mto_orders_to_be_considered)
            mto_stpl_ccr_order_loads = mto_stpl_filter_line_ccr_data.values('ccr').annotate(total_order_load=Coalesce(Sum('order_load'),Value(0), output_field=DecimalField())).order_by('ccr')
            mto_stpl_in_days = {}
            for data in mto_stpl_ccr_order_loads:
                if data['ccr'] not in mto_stpl_in_days:
                    ccr_detail = ccr_details_mapping.get(data['ccr'],{})
                    capacity = ccr_detail.get('capacity',0)
                    mto_stpl_in_days[data['ccr']] = (data['total_order_load'] / capacity) if capacity>0 else data['total_order_load']
                    # else data['total_order_load'] is not done in script but here its done to handle error on UI
            #start calculating FOL and STPL for MTA orders
            is_mta_capacity_reserved = DBRSettings.objects.get(flag = 'IsMTACapacityReserved').value
            logger.info('Fetched DBR setting value for flag IsMTACapacityReserved')
            mta_fol_in_days = {}
            mta_stpl_in_days = {}
            # do calculation only if MTA capacity is not
            if int(is_mta_capacity_reserved) == 0 or is_mta_capacity_reserved == 'False':
                #MTA orders FOL and STPL
                mta_order_data = scheduled_Orders.filter(vf_order_type = 'MTA')
                logger.info('Filtered MTA order data from scheduled_Orders')
                
                #get MTA order keys
                mta_order_keys = [data['order_key'] for data in mta_order_data]
 
                # MTA orders line ccr details
                mta_line_ccr_details = line_ccr_details.filter(order__in = mta_order_keys)
                logger.info('Filtered line ccr details for the MTA orders')
 
                # line ccr for filtered MTA FOL orders
                #mta_filter_line_ccr_data = mta_line_ccr_details.filter(order__in = mta_order_keys)
                mta_ccr_order_loads = mta_line_ccr_details.values('ccr').annotate(total_order_load=Sum('order_load')).order_by('ccr')     
                 
                # FOL data for MTA Orders          
                for data in mta_ccr_order_loads:
                    if data['ccr'] not in mta_fol_in_days and data['ccr'] is not None:
                        ccr_detail = ccr_details_mapping.get(data['ccr'],{})
                        capacity = ccr_detail.get('capacity',0)
                        if data['total_order_load'] is None:
                            data['total_order_load']= 0
                        mta_fol_in_days[data['ccr']] = (data['total_order_load'] / capacity) if capacity>0 else data['total_order_load']               
 
                #MTA order for STPL
                mta_order_for_stpl = mta_order_data.filter(bpp__gt = 0)
                order_key_for_mta_stpl = [data['order_key'] for data in mta_order_for_stpl]
                mta_stpl_filtered_line_ccr_data = mta_line_ccr_details.filter(order__in = order_key_for_mta_stpl)
                mta_stpl_ccr_order_load = mta_stpl_filtered_line_ccr_data.values('ccr').annotate(total_order_load=Sum('order_load')).order_by('ccr')
               
                for data in mta_stpl_ccr_order_load:
                    if data['ccr'] not in mta_stpl_in_days:
                        ccr_detail = ccr_details_mapping.get(data['ccr'],{})
                        capacity = ccr_detail.get('capacity',0)
                        if data['total_order_load'] is None:
                            data['total_order_load']= 0
                        mta_stpl_in_days[data['ccr']] = (data['total_order_load'] / capacity) if capacity>0 else data['total_order_load']
           
            # ccrs whose data needed to be updated in the fol data
            ccrs_of_line_ccr_details = [data['ccr'] for data in line_ccr_details]
            fol_data_to_be_created = []
            fol_data_to_be_updated = []
 
            # Getting CCR instances
            ccr_instances = CCRMaster.objects.all()
            logger.info('Fetched the ccr instances from CCR Master')
            ccr_instance_mapping = {data.ccr_id : data for data in ccr_instances}
            # getting fol data instances
            fol_data_instance_mapping = {data.ccr.ccr_id : data for data in fol_data_instance}
            unique_ccrs_in_line_ccr_details = set(ccrs_of_line_ccr_details)
            for ccr in unique_ccrs_in_line_ccr_details:
                mto_fol = mto_fol_in_days.get(ccr,0)
                mta_fol = mta_fol_in_days.get(ccr,0)
                mto_stpl = mto_stpl_in_days.get(ccr,0)
                mta_stpl = mta_stpl_in_days.get(ccr,0)
                fol_in_days = round((mto_fol + mta_fol) if mto_fol and mta_fol else (mto_fol if  mto_fol else mta_fol),2)
                fol_in_days_for_fol_end_date = round(fol_in_days,0)
                stpl_in_days = (mto_stpl + mta_stpl) if mto_stpl and mta_stpl else (mto_stpl if  mto_stpl else mta_stpl)
                todays_lno = ccr_next_working_date_map.get(ccr,None)
                todays_lno_date = 0
                if todays_lno:
                    todays_lno_date = todays_lno.get('lno',0)
                fol_end_date_qs = working_details.filter(lno =  todays_lno_date + fol_in_days_for_fol_end_date).values('working_date')
                fol_end_date =  fol_end_date_qs[0]['working_date'] if fol_end_date_qs else None
                if fol_end_date is not None:
                    if ccr in fol_data_instance_mapping:
                        fol_instance = fol_data_instance_mapping.get(ccr)
                        fol_instance.fol_in_days = fol_in_days
                        fol_instance.fol_end_date = fol_end_date
                        fol_instance.stpl_in_days = stpl_in_days
                        fol_data_to_be_updated.append(fol_instance)
                    else:
                        fol_data_to_be_created.append(
                            FOL_Data(
                            fol_end_date = fol_end_date,
                            fol_in_days = fol_in_days,
                            stpl_in_days = stpl_in_days,
                            ccr = ccr_instance_mapping.get(ccr),
                            occupied_qty_in_units = 0,
                            occupied_qty_in_mins = 0,
                        ))
 
            fol_data_fields = {
                'fol_end_date',
                'fol_in_days',
                'stpl_in_days',
            }
            with transaction.atomic():
                if fol_data_to_be_updated:
                    FOL_Data.objects.bulk_update(fol_data_to_be_updated,fol_data_fields)
                if fol_data_to_be_created:
                    FOL_Data.objects.bulk_create(fol_data_to_be_created)
               
            return api_response(msg="FOL and STPL calculated and data has been saved Successfully",status_code=status.HTTP_200_OK)
        except Exception as ex:
            logger.info(f'Some exception has been occured in the update fol and stpl view due to {str(ex)}')
            return api_response(msg=f'Some exception has been occured in the update fol and stpl view  due to {str(ex)}',status_code=status.HTTP_400_BAD_REQUEST)


class GetElapsedTimeDataView(APIView):
    pagination_class = CustomPagination
    @swagger_auto_schema(
        operation_description='get elapsed time for dept order wise data view',
        manual_parameters=[
            openapi.Parameter('graphflag',openapi.IN_QUERY,type=openapi.TYPE_INTEGER,description='graph flag'),
            openapi.Parameter('export', openapi.IN_QUERY, type=openapi.TYPE_INTEGER, description='Excel export parameters'), 
            openapi.Parameter('report_name', openapi.IN_QUERY, type=openapi.TYPE_STRING, description='report name parameter'),
        ],
          responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No data Found"),
            400: openapi.Response(description="Bad Request"),
        }   
    )
    def get(self,request):
        return self.getelapsedtimeData(request)
    
    def put(self,request):
        return self.getelapsedtimeData(request,method = 'PUT')

    def getelapsedtimeData(self,request,method='GET'):
        try:
            graphflag = request.GET.get('graphflag')
            graph_params = bool(int(graphflag)) if graphflag else False

            horizon_date = 7  #configurable quantity
            percentage_of_buffer = 0.15
            todays_date = date.today()
            new_horizon_date = todays_date - timedelta(days=horizon_date)  #first day in past, except current week

            filter_data = request.data
            export = request.GET.get('export')
            report_name = request.GET.get('report_name')
            export_params = bool(int(export)) if export else False
            headers = None 
            if filter_data:
                headers = filter_data.get('headers') if 'headers' in filter_data else None
            
            order_wip_details = Closed_Order_WIPDetails.objects.values(
                'order_key','wip_on_hand','elapsed_days','entered_on','exited_on','dept','mfg_balance','item_code','dept__dept_name','dept__dept_id'
            )

            #applying thr
            order_wip_details = filer_order_wip_by_params(order_wip_details,filter_data)

            order_wip_details_of_past_week = order_wip_details.filter(exited_on__range = [new_horizon_date,todays_date])
            order_id_set = set(data['order_key'] for data in order_wip_details_of_past_week)
            elapsed_days_details_for_dept = order_wip_details.filter(order_key__in = order_id_set)
            logger.info('Fetched the data for last 7 days for grid')
            product_permissions,location_permissions,is_admin = GetUserDetails(filter_data)
            logger.info('Fetched the user details for the permissions')

            order_data = ClosedOrders.objects.filter(order_key__in = order_id_set).values('bpp','order_type__desc','plant','plant__plant_name',
            'line_id','item__item_code','total_qty','due_date','item__item_description','vf_order_type',
            'customer__cust_name','customer__cust_code','ccr__ccr_id','dept__dept_id','order_value',
            'order_id','order_key','color','closure_date','pending_qty')
            order_data = DataPermissionFilterForOrderData(order_data,product_permissions,location_permissions,is_admin)
            logger.info('Filtered the order data based on the permissions of the user')

            #Applying filters to the closed orders
            order_data = filter_order_data_by_params(order_data,filter_data)

            logger.info('Fetched the order data for that specific order of last 7 days')

            order_plant_map = {data['order_key'] : data['plant__plant_name'] for data in order_data}
            logger.info('Order plant mapping for plant dept mapping of order wip details')

            order_dept_elapsed_time = {}
            for data in elapsed_days_details_for_dept:
                order_key = data['order_key']
                if order_key not in order_dept_elapsed_time:
                    order_dept_elapsed_time[order_key] = {}
                if data['dept__dept_name'] not in order_dept_elapsed_time[order_key]:
                    if data['entered_on'] is not None:
                        order_dept_elapsed_time[order_key][data['dept__dept_name']] = (data['exited_on'] - data['entered_on']).days if data['exited_on'] is not None else (date.today() - data['entered_on']).days
            
            lead_time = {}
            for order,value in order_dept_elapsed_time.items():
                if order not in lead_time:
                    lead_time[order] = 0
                for dept,days in value.items():
                    lead_time[order]+=days

            data_for_grid = []
            filtered_order_data = order_data.filter(order_key__in = [data['order_key'] for data in elapsed_days_details_for_dept])
            for order in filtered_order_data:
                order_key = order['order_key']
                lead_time_in_days = lead_time.get(order_key,0)
                dept_details = order_dept_elapsed_time.get(order_key,{})
                tags = 0
                pending_qty = order['pending_qty'] if order['pending_qty'] is not None else 0
                on_time_failed = order['due_date'] < order['closure_date'] if order['closure_date'] is not None and order['due_date'] is not None else 0
                if on_time_failed is True and pending_qty >0:
                    tags = OTIFTags.OT_False_IF_False
                elif on_time_failed is False and pending_qty==0:
                    tags = OTIFTags.OT_True_IF_True
                elif on_time_failed is True and pending_qty==0:
                    tags = OTIFTags.OT_False_IF_True
                else:
                    tags = OTIFTags.OT_True_IF_False
                combined_data = {
                    'oid' : order['order_id'],
                    'lid' : order['line_id'],
                    'cn' : order['customer__cust_name'],
                    'cc' : order['customer__cust_code'],
                    'pl' : order['plant'],
                    'pn' : order['plant__plant_name'],
                    'bpp' : order['bpp'],
                    'cl' : order['color'],
                    'ok' : order['order_key'],
                    'ot' : order['order_type__desc'],
                    'ic' : order['item__item_code'],
                    'oqty' : order['total_qty'],
                    'dd' : order['due_date'],
                    'ddtl' : dept_details,
                    'lt' : lead_time_in_days,
                    'tg' : tags
                }
                data_for_grid.append(combined_data)
            logger.info('Data for grid has been generated')
            
            if export_params:
                return ExcelExportData(data_for_grid, report_name, eReportName.ElapseTime.value, headers)
            if graph_params:
                dept_set = set()
                data_for_box_plot = {}
                for data in elapsed_days_details_for_dept:
                    order_key = data['order_key']
                    dept_set.add(data['dept'])
                    order_plant = order_plant_map.get(order_key,None)
                    if order_plant is not None and data['exited_on'] is not None:
                        dept_plant_key = (order_plant,data['dept__dept_name'])
                        if dept_plant_key not in data_for_box_plot:
                            data_for_box_plot[dept_plant_key] = []
                        if data['entered_on'] is not None:
                            data_for_box_plot[dept_plant_key].append(
                                (data['exited_on'] - data['entered_on']).days
                            )
                logger.info('Data for quartile division is generated')

                quartile_division_based_on_plant_dept = {}
                for key,value in data_for_box_plot.items():
                    if str(key) not in quartile_division_based_on_plant_dept:
                        quartile_division_based_on_plant_dept[str(key)] = {}
                    quartiles_values = calculate_quartiles_and_whiskers(value)
                    if None not in quartiles_values:
                        quartile_division_based_on_plant_dept[str(key)] = {
                            'q1' : quartiles_values[0],
                            'q2' : quartiles_values[1],
                            'q3' : quartiles_values[2],
                            'lw' : quartiles_values[3],
                            'uw' : quartiles_values[4],
                            'cl' : 'Grey'
                        }
                logger.info('Quartile division for current week generated successfully')

                data_for_four_weeks_from_last_week = {}
                last_week_last_day = date.today() - timedelta(days=7)
                day_in_last_month =  last_week_last_day - relativedelta(months=1)
                elapsed_days_data_for_dept_for_last_four_weeks = order_wip_details.filter(exited_on__range = [day_in_last_month,last_week_last_day],dept__in = dept_set).values(
                    'order_key','wip_on_hand','elapsed_days','entered_on','exited_on','dept','mfg_balance','item_code','dept__dept_name'
                )
                logger.info('Fetched the previous 1 month data for analysis')

                order_keys_for_history_data = [data['order_key'] for data in elapsed_days_data_for_dept_for_last_four_weeks]

                order_data_for_previous_month = ClosedOrders.objects.filter(order_key__in = order_keys_for_history_data).values('bpp','order_type__desc','plant','plant__plant_name',
                'line_id','item__item_code','total_qty','due_date','item__item_description','vf_order_type',
                'customer__cust_name','customer__cust_code','ccr__ccr_id','dept__dept_id','order_value',
                'order_id','order_key','color','closure_date','pending_qty')
                logger.info('Fetched the previous 1 month order data for analysis')
                order_data_for_previous_month = DataPermissionFilterForOrderData(order_data_for_previous_month,product_permissions,location_permissions,is_admin)
                logger.info('Filtered the closed order data based on the permissions of the user')
                order_data_for_previous_month = filter_order_data_by_params(order_data_for_previous_month,filter_data)

                order_plant_map_for_history_data = {data['order_key'] : data['plant__plant_name'] for data in order_data_for_previous_month}
                for data in elapsed_days_data_for_dept_for_last_four_weeks:
                    order_key = data['order_key']
                    order_plant = order_plant_map_for_history_data.get(order_key,None)
                    if order_plant is not None and data['exited_on'] is not None:
                        dept_plant_key = (order_plant,data['dept__dept_name'])
                        if dept_plant_key not in data_for_four_weeks_from_last_week:
                            data_for_four_weeks_from_last_week[dept_plant_key] = []
                        if data['entered_on'] is not None:
                            data_for_four_weeks_from_last_week[dept_plant_key].append(
                                (data['exited_on'] - data['entered_on']).days
                            )

                quartile_division_data_for_dept_history = {}
                for key,value in data_for_four_weeks_from_last_week.items():
                    if str(key) not in quartile_division_data_for_dept_history:
                        quartile_division_data_for_dept_history[str(key)] = {}
                    quartiles_values = calculate_quartiles_and_whiskers(value)
                    if None not in quartiles_values:
                        quartile_division_data_for_dept_history[str(key)] = {
                                'q1' : quartiles_values[0],
                                'q2' : quartiles_values[1],
                                'q3' : quartiles_values[2],
                                'lw' : quartiles_values[3],
                                'uw' : quartiles_values[4],
                            }

                for dept_plant,quartiles in quartile_division_based_on_plant_dept.items():
                    if dept_plant in quartile_division_data_for_dept_history:
                        q2_history = quartile_division_data_for_dept_history.get(dept_plant,0).get('q2',0)
                        q2_for_current_week = quartiles.get('q2',None)
                        if q2_for_current_week > (q2_history + percentage_of_buffer*q2_history):
                            quartiles['cl'] = 'Red'
                        
                return api_response(data = quartile_division_based_on_plant_dept,msg='graph data fetched successfully',status_code=status.HTTP_200_OK)
            
            paginator = CustomPagination()
            paginated_response_data = paginator.paginate_queryset(data_for_grid, request)

            logger.info("Returning the paginated response for elapsed time dept wise for orders")
            return paginator.get_paginated_response(paginated_response_data, msg="Elapsed Time data fetched successfully", status_code=status.HTTP_200_OK)
        except Exception as ex:
            logger.info(f'An Exception has occured in the elapsed time data view due to {str(ex)}')
            return api_response(msg=f'An Exception has occured in the elapsed time data view due to {str(ex)}',status_code=status.HTTP_400_BAD_REQUEST)


class ElapsedTimeForPlantAndDeptView(APIView):
    @swagger_auto_schema(
        operation_description='get elapsed time data for dept and plant',
        manual_parameters=[
            openapi.Parameter('dept', openapi.IN_QUERY, type=openapi.TYPE_STRING, description='dept'),
            openapi.Parameter('plant', openapi.IN_QUERY, type=openapi.TYPE_STRING, description='plant')
        ],
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No data Found"),
            400: openapi.Response(description="Bad Request"),
        } 
    )
    
    def process_month_data(self, start_date, end_date, order_wip_details, order_plant_map):
        wip_details = order_wip_details.filter(exited_on__range=[start_date, end_date])
        data_for_quartile_division = [
            (data['exited_on'] - data['entered_on']).days
            for data in wip_details
            if order_plant_map.get(data['order_key']) is not None and data['exited_on'] is not None
        ]
        
        if data_for_quartile_division:
            return calculate_quartiles_and_whiskers(data_for_quartile_division)
        return None
    
    def get_order_wip_details(self, dept, plant, start_date, end_date):
        order_wip_details = Closed_Order_WIPDetails.objects.filter(
            dept=dept, exited_on__range=[start_date, end_date]
        ).values('order_key', 'wip_on_hand', 'elapsed_days', 'entered_on', 'exited_on', 'mfg_balance', 'dept', 'item_code')
        logger.info('Fetched the data for the range from order wip details')
        
        order_key_list = [data['order_key'] for data in order_wip_details]
        order_plant_details = ClosedOrders.objects.filter(order_key__in=order_key_list, plant=plant).values('order_key', 'plant')
        logger.info('Fetched the data for order plant and dept mapping')
        
        order_plant_map = {data['order_key']: data['plant'] for data in order_plant_details}
        return order_wip_details, order_plant_map
    
    def process_quartile_data(self, order_wip_details, order_plant_map, start_date, end_date, label):
        data = self.process_month_data(start_date, end_date, order_wip_details, order_plant_map)
        if  data:
            return {
                label: {
                    'q1': data[0],
                    'q2': data[1],
                    'q3': data[2],
                    'lw': data[3],
                    'uw': data[4],
                }
            }
        return {}

    def get(self, request):
        try:
            dept = request.GET.get('dept')
            plant = request.GET.get('plant')
            if dept is None or plant is None:
                return api_response(msg='dept or plant cannot be null', status_code=status.HTTP_400_BAD_REQUEST)
            
            todays_date = date.today()
            graph_data = {}
            if todays_date.day == 1:
                three_months_ago = todays_date - relativedelta(months=3)
                three_months_ago = three_months_ago.replace(day=1)
                two_months_ago = three_months_ago + relativedelta(months=1)
                two_months_ago = two_months_ago.replace(day=1)
                one_month_ago = todays_date - relativedelta(months=1)
                one_month_ago = one_month_ago.replace(day=1)
                current_month_start = todays_date.replace(day=1)
            else:
                two_months_ago = todays_date - relativedelta(months=2)
                two_months_ago = two_months_ago.replace(day=1)
                one_month_ago = two_months_ago + relativedelta(months=1)
                one_month_ago = one_month_ago.replace(day=1)
                current_month_start = todays_date.replace(day=1)
            
            order_wip_details, order_plant_map = self.get_order_wip_details(dept, plant, two_months_ago, todays_date)
            
            if todays_date.day == 1:
                # Process 3 months ago
                three_months_ago_last_day = two_months_ago - timedelta(days=1)
                graph_data.update(self.process_quartile_data(order_wip_details, order_plant_map, three_months_ago, three_months_ago_last_day, three_months_ago.strftime("%b %Y")))

                # Process 2 months ago
                two_months_ago_last_day = one_month_ago - timedelta(days=1)
                graph_data.update(self.process_quartile_data(order_wip_details, order_plant_map, two_months_ago, two_months_ago_last_day, two_months_ago.strftime("%b %Y")))

                # Process last month's data by week
                for week_num in range(1, 6):
                    week_start = one_month_ago + timedelta(days=(week_num - 1) * 7)
                    week_end = min(one_month_ago + timedelta(days=week_num * 7 - 1), current_month_start - timedelta(days=1))
                    if week_start > current_month_start - timedelta(days=1):
                        break
                    week_key = f"{one_month_ago.strftime('%b %Y')} - Week {week_num}"
                    graph_data.update(self.process_quartile_data(order_wip_details, order_plant_map, week_start, week_end, week_key))

                # Process the fourth week
                fourth_week_start = current_month_start + timedelta(days=7)
                fourth_week_end = min(fourth_week_start + timedelta(days=7), todays_date)
                fourth_week_key = f"{current_month_start.strftime('%b %Y')} - Week 4"
                graph_data.update(self.process_quartile_data(order_wip_details, order_plant_map, fourth_week_start, fourth_week_end, fourth_week_key))
            else:
                # Process 2 months ago
                two_months_ago_last_day = one_month_ago - timedelta(days=1)
                graph_data.update(self.process_quartile_data(order_wip_details, order_plant_map, two_months_ago, two_months_ago_last_day, two_months_ago.strftime("%b %Y")))

                # Process last month
                one_month_ago_last_day = current_month_start - timedelta(days=1)
                graph_data.update(self.process_quartile_data(order_wip_details, order_plant_map, one_month_ago, one_month_ago_last_day, one_month_ago.strftime("%b %Y")))

                # Process current month's data by week
                for week_num in range(1, 6):
                    week_start = current_month_start + timedelta(days=(week_num - 1) * 7)
                    week_end = min(current_month_start + timedelta(days=week_num * 7 - 1), todays_date)
                    if week_start > todays_date:
                        break
                    week_key = f"{current_month_start.strftime('%b %Y')} - Week {week_num}"
                    graph_data.update(self.process_quartile_data(order_wip_details, order_plant_map, week_start, week_end, week_key))

                # Process the fourth week
                fourth_week_start = current_month_start + timedelta(days=7*4)
                fourth_week_end = min(fourth_week_start + timedelta(days=7), todays_date)
                fourth_week_key = f"{current_month_start.strftime('%b %Y')} - Week 4"
                graph_data.update(self.process_quartile_data(order_wip_details, order_plant_map, fourth_week_start, fourth_week_end, fourth_week_key))
            
            return api_response(data=graph_data, msg='Elapsed time data for graph fetched successfully', status_code=status.HTTP_200_OK)
        
        except Exception as ex:
            logger.info(f'An Exception has occurred in fetching the elapsed days data for {dept} and {plant} due to {str(ex)}')
            return api_response(msg=f'An Exception has occurred in fetching the elapsed days data for {dept} and {plant} due to {str(ex)}', status_code=status.HTTP_400_BAD_REQUEST)


class LeadTimeForOrdersView(APIView):
    pagination_class = CustomPagination

    @swagger_auto_schema(
        operation_description='Lead time for orders data',
        manual_parameters=[
            openapi.Parameter('graphflag', openapi.IN_QUERY, type=openapi.TYPE_INTEGER, description='Graph flag'),
            openapi.Parameter('export', openapi.IN_QUERY, type=openapi.TYPE_INTEGER, description='Excel export parameters'), 
            openapi.Parameter('report_name', openapi.IN_QUERY, type=openapi.TYPE_STRING, description='report name parameter'),
        ],
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No data Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )
    def process_month_data(self, start_date, end_date, closed_orders):
        closed_orders_data = closed_orders.filter(closure_date__range=[start_date, end_date])
        data_for_quartile_division = [data['lead_time'].days for data in closed_orders_data]
        if data_for_quartile_division:
            return calculate_quartiles_and_whiskers(data_for_quartile_division)
        return None

    def process_weekly_data(self, start_date, end_date, closed_orders, graph_data, month_name):
        weekly_data = self.process_month_data(start_date, end_date, closed_orders)
        if weekly_data:
            week_key = f"{month_name} - Week {((start_date.day - 1) // 7) + 1}"
            graph_data[week_key] = {
                'q1': weekly_data[0],
                'q2': weekly_data[1],
                'q3': weekly_data[2],
                'lw': weekly_data[3],
                'uw': weekly_data[4],
            }

        # Check if the third week is past
        third_week_end = start_date + timedelta(days=21)
        if third_week_end < end_date:
            # Calculate the start date for the fourth week
            fourth_week_start = third_week_end + timedelta(days=1)
            fourth_week_end = fourth_week_start + timedelta(days=7)

            # Check if the fourth week end is past the end date
            if fourth_week_end > end_date:
                fourth_week_end = end_date

            # Process the data for the fourth week
            fourth_week_data = self.process_month_data(fourth_week_start, fourth_week_end, closed_orders)
            if fourth_week_data:
                week_key = f"{month_name} - Week {((fourth_week_start.day - 1) // 7) + 1}"
                graph_data[week_key] = {
                    'q1': fourth_week_data[0],
                    'q2': fourth_week_data[1],
                    'q3': fourth_week_data[2],
                    'lw': fourth_week_data[3],
                    'uw': fourth_week_data[4],
                }
    
    def get(self,request):
        return self.getleadtimeorderData(request)
    
    def put(self,request):
        return self.getleadtimeorderData(request,method = 'PUT')

    def getleadtimeorderData(self, request,method = 'GET'):
        try:
            headers = None
            if method == 'PUT':
                data = request.data
                headers = data.get('headers',{}) if data else None
            else:
                data = None 
            export = request.GET.get('export')
            export_param = bool(int(export)) if export else None
            report_name = request.GET.get('report_name')
            graphflag = request.GET.get('graphflag')
            graph_param = bool(int(graphflag)) if graphflag else False
            today = date.today()
            three_months_ago_date = today - relativedelta(months=3)
            three_months_ago_date = three_months_ago_date.replace(day=1)
            filter_data = request.data
            product_permissions,location_permissions,is_admin = GetUserDetails(filter_data)
            logger.info('Permission data is fetched from the payload')

            closed_orders = ClosedOrders.objects.filter(
                actual_released_date__isnull=False,
                closure_date__range=[three_months_ago_date, today]
            ).values(
                'bpp', 'order_type__desc', 'plant', 'plant__plant_name', 'line_id', 'item__item_code','ccr__ccr_id',
                'total_qty', 'due_date', 'customer__cust_name', 'customer__cust_code', 'order_id','vf_order_type','item__item_description',
                'order_key', 'color', 'closure_date', 'actual_released_date', 'order_attributes','dept__dept_id','order_value',
                'line_order_attributes', 'item_attributes', 'customer_attributes','pending_qty','expected_due_date', 'computed_line_attributes'
            ).annotate(lead_time=ExpressionWrapper(F('closure_date') - F('actual_released_date'), output_field=DurationField()))
            logger.info('Fetch the closed order data')
            
            closed_orders = DataPermissionFilterForOrderData(closed_orders,product_permissions,location_permissions,is_admin)
            logger.info('Filtered the closed order data based on the permissions of the user')
            
            #Applying filter on the closed order data
            closed_orders = filter_order_data_by_params(closed_orders,filter_data)

            data_for_grid = []
            for order in closed_orders:
                tags = 0
                pending_qty = order['pending_qty']
                on_time_failed = order['due_date'] < order['closure_date'] if order['closure_date'] is not None and order['due_date'] is not None else 0
                if on_time_failed is True and pending_qty >0:
                    tags = OTIFTags.OT_False_IF_False
                elif on_time_failed is False and pending_qty==0:
                    tags = OTIFTags.OT_True_IF_True
                elif on_time_failed is True and pending_qty==0:
                    tags = OTIFTags.OT_False_IF_True
                else:
                    tags = OTIFTags.OT_True_IF_False

                if export_param:
                        OTIF_tag_value = getOTIFStatusValue(tags)

                combined_data = {
                    'bpp': order['bpp'],
                    'ot': order['order_type__desc'],
                    'pc': order['plant'],
                    'pn': order['plant__plant_name'],
                    'lid': order['line_id'],
                    'ic': order['item__item_code'],
                    'id': order['item__item_description'],
                    'oq': order['total_qty'],
                    'dd': order['due_date'],
                    'cn': order['customer__cust_name'],
                    'cc': order['customer__cust_code'],
                    'oid': order['order_id'],
                    'ok': order['order_key'],
                    'cl': order['color'],
                    'cd': order['closure_date'],
                    'ar': order['actual_released_date'],
                    'crdd' : order['expected_due_date'],
                    'lt': order['lead_time'].days, 
                    'tg' : OTIF_tag_value if export_param else tags 
                }
                line_attr = order['line_order_attributes']
                if line_attr:
                    combined_data.update(line_attr)
                
                # Update combined_data with order_attributes
                order_attr = order['order_attributes']
                if order_attr:
                    combined_data.update(order_attr)
                
                comp_line_attr = order['computed_line_attributes']
                if comp_line_attr:
                    combined_data.update(comp_line_attr)

                # Update combined_data with item_attributes
                item_attr = order['item_attributes']
                if item_attr:
                    combined_data.update(item_attr)
                
                # Update combined_data with customer_attributes
                customer_attr = order['customer_attributes']
                if customer_attr:
                    combined_data.update(customer_attr)

                data_for_grid.append(combined_data)
            logger.info('Data for grid has been fetched')
            if export_param and (not graph_param):
                if report_name and headers:
                    return ExcelExportData(data_for_grid,report_name, eReportName.LeadTime.value, headers)
                else:
                    return api_response(msg=f'report name or header is not provided', status_code=status.HTTP_400_BAD_REQUEST)
            if (not graph_param) and (not export_param):
                paginator = CustomPagination()
                paginated_response_data = paginator.paginate_queryset(data_for_grid, request)
                logger.info("Returning the paginated response for lead time for orders")
                return paginator.get_paginated_response(paginated_response_data, msg="Lead time data fetched successfully", status_code=status.HTTP_200_OK)
            else:
                graph_data = {}
                if today.day == 1:
                    three_months_ago = today - relativedelta(months=3)
                    three_months_ago = three_months_ago.replace(day=1)
                    two_months_ago = three_months_ago + relativedelta(months=1)
                    one_month_ago = today - relativedelta(months=1)
                    one_month_ago = one_month_ago.replace(day=1)
                    current_month_start = today.replace(day=1)

                    # Process data for three months ago
                    three_months_ago_last_day = two_months_ago - timedelta(days=1)
                    three_months_ago_data = self.process_month_data(three_months_ago, three_months_ago_last_day, closed_orders)
                    if (three_months_ago_data):
                        graph_data[three_months_ago.strftime("%b %Y")] = {
                            'q1': three_months_ago_data[0],
                            'q2': three_months_ago_data[1],
                            'q3': three_months_ago_data[2],
                            'lw': three_months_ago_data[3],
                            'uw': three_months_ago_data[4],
                        }

                    # Process data for two months ago
                    two_months_ago_last_day = one_month_ago - timedelta(days=1)
                    two_months_ago_data = self.process_month_data(two_months_ago, two_months_ago_last_day, closed_orders)
                    if (two_months_ago_data):
                        graph_data[two_months_ago.strftime("%b %Y")] = {
                            'q1': two_months_ago_data[0],
                            'q2': two_months_ago_data[1],
                            'q3': two_months_ago_data[2],
                            'lw': two_months_ago_data[3],
                            'uw': two_months_ago_data[4],
                        }

                    # Process last month's data by week
                    for week_num in range(1, 6):
                        week_start = one_month_ago + timedelta(days=(week_num - 1) * 7)
                        week_end = min(one_month_ago + timedelta(days=week_num * 7 - 1), current_month_start - timedelta(days=1))
                        if week_start > current_month_start - timedelta(days=1):
                            break
                        self.process_weekly_data(week_start, week_end, closed_orders, graph_data, one_month_ago.strftime('%b %Y'))

                    logger.info('Proess the data for the last 3 months if today is the first day of the month')
                # Handle case when today is not the first day of the month
                else:
                    two_months_ago = today - relativedelta(months=2)
                    two_months_ago = two_months_ago.replace(day=1)
                    one_month_ago = two_months_ago + relativedelta(months=1)
                    one_month_ago = one_month_ago.replace(day=1)
                    current_month_start = today.replace(day=1)

                    # Process data for two months ago
                    two_months_ago_last_day = one_month_ago - timedelta(days=1)
                    two_months_ago_data = self.process_month_data(two_months_ago, two_months_ago_last_day, closed_orders)
                    if (two_months_ago_data):
                        graph_data[two_months_ago.strftime("%b %Y")] = {
                            'q1': two_months_ago_data[0],
                            'q2': two_months_ago_data[1],
                            'q3': two_months_ago_data[2],
                            'lw': two_months_ago_data[3],
                            'uw': two_months_ago_data[4],
                        }

                    # Process data for one month ago
                    one_month_ago_last_day = current_month_start - timedelta(days=1)
                    one_month_ago_data = self.process_month_data(one_month_ago, one_month_ago_last_day, closed_orders)
                    if (one_month_ago_data):
                        graph_data[one_month_ago.strftime("%b %Y")] = {
                            'q1': one_month_ago_data[0],
                            'q2': one_month_ago_data[1],
                            'q3': one_month_ago_data[2],
                            'lw': one_month_ago_data[3],
                            'uw': one_month_ago_data[4],
                        }

                    # Process current month's data by week
                    for week_num in range(1, 6):
                        week_start = current_month_start + timedelta(days=(week_num - 1) * 7)
                        week_end = min(current_month_start + timedelta(days=week_num * 7 - 1), today)
                        if week_start > today:
                            break
                        self.process_weekly_data(week_start, week_end, closed_orders, graph_data, current_month_start.strftime('%b %Y'))
                    logger.info('Proess the data for the last 3 months if today is not the first day of the month')
                return api_response(data=graph_data, msg='Lead time data fetched successfully', status_code=status.HTTP_200_OK)
        except Exception as ex:
            logger.info(f'An exception occurred while fetching the data for the lead time API due to {str(ex)}')
            return api_response(msg=f'An exception occurred while fetching the data for the lead time API due to {str(ex)}', status_code=status.HTTP_400_BAD_REQUEST)



class BomLevelExplosionView(APIView):
    @swagger_auto_schema(
    operation_description='DDQ - Get level wise Data for production batchwise component allocation',
    manual_parameters=[
            openapi.Parameter('oid',openapi.IN_QUERY,type=openapi.TYPE_STRING,description='order id',required=True),
            openapi.Parameter('lid',openapi.IN_QUERY,type=openapi.TYPE_STRING,description='line id',required=True),
        ],
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No data Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )
    def add_child_to_parent(self, parent_list, parent_code, child_data):
        for item in parent_list:
            if item['rmc'] == parent_code:
                item['child'].append(child_data)
                return True
            if self.add_child_to_parent(item['child'], parent_code, child_data):
                return True
        return False

    def flatten_hierarchy(self, node, hierarchy, flattened_list):
        new_hierarchy = hierarchy + [node['rmc']]
        flattened_list.append({
            'path': new_hierarchy,
            
                'rmc': node['rmc'],
                'id': node['id'],
                
                'qty': node['qty'],
                'soh': node['soh'],
                'wip': node['wip'],
                'gap': node['gap'],
            
        })
        for child in node['child']:
            self.flatten_hierarchy(child, new_hierarchy, flattened_list)

    def get(self, request):
        try:
            order_id = request.GET.get('oid')
            line_id = request.GET.get('lid')
            if not order_id or not line_id:
                return api_response(msg='The order id and line id cannot be null')

            level_wise_component_allocation = BatchwiseProductionComponentAllocation.objects.filter(
                order_id=order_id, line_item=line_id).values(
                'srl_no', 'order_id', 'line_item', 'item_code', 'plant_code', 'parent_code', 'bom_level',
                'order_qty', 'stock_on_hand', 'stock_in_qc', 'stock_in_transit', 'order_remaining',
                'identifier', 'simulated_qty', 'open_po', 'item_srl_no'
            )

            if not level_wise_component_allocation:
                return api_response(msg='The explosion data for this order is not available',status_code=status.HTTP_200_OK)

            item_descriptions = {order['item_code']: order['item_description'] for order in ItemMaster.objects.filter(
                item_code__in=[order['item_code'] for order in level_wise_component_allocation]).values()}

            rm_allocated = {}
            for order in level_wise_component_allocation:
                rm_key = (order['order_id'], order['line_item'])
                if rm_key not in rm_allocated:
                    rm_allocated[rm_key] = {}
                key = (order['order_id'], order['line_item'], order['item_code'])
                if key not in rm_allocated[rm_key] and order['bom_level'] == 1:
                    rm_allocated[rm_key][key] = {}
                if order['bom_level'] == 1:
                    rm_allocated[rm_key][key] = {
                        'rmc': order['item_code'],
                        'id': item_descriptions.get(order['item_code']),
                        'bl': order['bom_level'] - 1,
                        'qty': order['order_qty'],
                        'soh': order['stock_on_hand'],
                        'wip': order['stock_in_qc'] + order['stock_in_transit'],
                        'gap': order['order_qty'] - (order['stock_on_hand'] + order['stock_in_qc'] + order['stock_in_transit']),
                        'child': []
                    }
                else:
                    parent_found = False
                    # Check top level
                    for parent_item_key, parent_item_data in rm_allocated[rm_key].items():
                        if parent_item_key[2] == order['parent_code']:
                            if 'child' not in parent_item_data:
                                parent_item_data['child'] = []
                            parent_item_data['child'].append({
                                'rmc': order['item_code'],
                                'id': item_descriptions.get(order['item_code']),
                                'bl': order['bom_level'] - 1,
                                'qty': order['order_qty'],
                                'soh': order['stock_on_hand'],
                                'wip': order['stock_in_qc'] + order['stock_in_transit'],
                                'gap': order['order_qty'] - (order['stock_on_hand'] + order['stock_in_qc'] + order['stock_in_transit']),
                                'child': []
                            })
                            parent_found = True
                            break

                    # Handle nested children if parent not found at the top level
                    if not parent_found:
                        for parent_item_key, parent_item_data in rm_allocated[rm_key].items():
                            if self.add_child_to_parent(parent_item_data['child'], order['parent_code'], {
                                'rmc': order['item_code'],
                                'id': item_descriptions.get(order['item_code']),
                                'bl': order['bom_level'] - 1,
                                'qty': order['order_qty'],
                                'soh': order['stock_on_hand'],
                                'wip': order['stock_in_qc'] + order['stock_in_transit'],
                                'gap': order['order_qty'] - (order['stock_on_hand'] + order['stock_in_qc'] + order['stock_in_transit']),
                                'child': []
                            }):
                                parent_found = True
                                break

            # Flattening the hierarchy
            heriarchical_data = []
            rm_key = (order_id, line_id)
            rm_data = rm_allocated.get(rm_key)
            for key, value in rm_data.items():
                self.flatten_hierarchy(value, [], heriarchical_data)
            return api_response(data=heriarchical_data, msg='Data has been fetched successfully', status_code=status.HTTP_200_OK)

        except Exception as ex:
            logger.error(f'There has been an exception in fetching the level wise data due to {str(ex)}')
            return api_response(msg=f'There has been an exception in fetching the level wise data due to {str(ex)}', status_code=status.HTTP_400_BAD_REQUEST)

class OverAllBMReportView(APIView):
    @swagger_auto_schema(
        operation_description='Get combined department-wise BM report and WIP data',
        manual_parameters=[
            openapi.Parameter('avawip', openapi.IN_QUERY, type=openapi.TYPE_INTEGER, description='Order with full WIP', required=True),
            openapi.Parameter('page', openapi.IN_QUERY, type=openapi.TYPE_INTEGER, description='Page number'),
            openapi.Parameter('page_size', openapi.IN_QUERY, type=openapi.TYPE_INTEGER, description='Page size'),
            openapi.Parameter('export', openapi.IN_QUERY, type=openapi.TYPE_INTEGER, description='Set to 1 to export to Excel'),
        ],
        responses={
            200: openapi.Response(description="Successful response"),
            400: openapi.Response(description="Bad Request"),
            500: openapi.Response(description="Internal Server Error"),
        }
    )
    def put(self, request):
        try:
            avawip = request.GET.get('avawip')
            export = request.GET.get('export')
            export_param = bool(int(export)) if export else False
            data  = request.data
            page = int(request.GET.get('page'))
            page_size = int(request.GET.get('page_size'))
                       
            if data: 
                headers = data.get('headers',{})
            
            isBomExplosion_param = request.GET.get('isBomExplosion')
            isBomExplosion = bool(int(isBomExplosion_param)) if isBomExplosion_param else False

            report_name = request.GET.get('report_name')
            
            data = request.data
            headers = data.get('headers', {}) if data else {}
            if avawip is None:
                return api_response(msg='avawip parameter is required', status_code=status.HTTP_400_BAD_REQUEST)

            all_data = 1

            bm_report_view = DeptWiseBMReportView()
            bm_report_request = request
            bm_report_request.GET = request.GET.copy()
            bm_report_request.GET['alldata'] = all_data
            bm_report_request.GET['avawip'] = request.GET.get('avawip')
            bm_report_request.GET['analytics'] = request.GET.get('analytics')
            bm_report_request.GET['page'] = page
            bm_report_request.GET['page_size'] = page_size
            bm_report_request.GET['export'] = export
            bm_report_response = bm_report_view.put(request=bm_report_request)

            if bm_report_response.status_code != status.HTTP_200_OK:
                raise Exception("BM report data fetching failed")

            bm_report_data = bm_report_response.data.get('data', [])
            order_keys = [order['ok'] for order in bm_report_data.get('result',[])]
            if not order_keys:
                return api_response(msg='No record found for the data', status_code=status.HTTP_200_OK)

            dept_wip_view = DepartmentWiseWIPForOrdersView()
            dept_wip_request = request._request
            dept_wip_request.POST = dept_wip_request.POST.copy()
            dept_wip_request.POST.update({'ok': order_keys})
            dept_wip_response = dept_wip_view.post(request=dept_wip_request)

            if dept_wip_response.status_code != status.HTTP_200_OK:
                raise Exception("WIP data fetching failed")

            dept_wip_data = dept_wip_response.data.get('data', {})
            combined_data = []
            
            for order in bm_report_data.get('result'):
                order_key = order.get('ok')
                wip_info = dept_wip_data.get(order_key, {})
                combined_data.append({
                    **order,
                    'ddtl': wip_info,
                })
            
            if export_param and headers:
                order_ids = []
                line_ids = []
                if isBomExplosion:
                    for item in combined_data:
                        order_id = item.get('oid')
                        line_id = item.get('lid')
                        order_ids.append(order_id)
                        line_ids.append(line_id)
                        # if not order_id or not line_id:
                    bom_explosion_view = BomLevelExplosionForExcelExportView()
                    bom_query_dict  = request
                    bom_query_dict.data['oids'] = order_ids
                    bom_query_dict.data['lids'] = line_ids
                    bom_reponse = bom_explosion_view.post(request=bom_query_dict)
                    if bom_reponse.status_code == status.HTTP_200_OK:
                        bom_explosion_data = bom_reponse.data.get('data',{})
                    else:
                        bom_explosion_data = {}

                    if bom_explosion_data :
                        for item in combined_data:
                            rm_key = (item.get('oid'),item.get('lid'))
                            item['bomexplosion'] = bom_explosion_data.get(rm_key,[])

                
                return CustomExcelExport(
                    combined_data,
                    report_name,
                    headers,
                    isGrouped=True,
                    isChildren=isBomExplosion,
                    child_element=eChildName.bomexplosion.value,
                    name_of_report_parent=eReportName.bm_report.value,
                    name_of_report_child=eReportName.bom_explosion.value
                )

            paginator = MTOPagination()
            paginated_response_data = paginator.create_paginated_response( request , combined_data, bm_report_data.get('nop'), bm_report_data.get('count') )
            return api_response(
                data = paginated_response_data,
                msg="OverAll BM report and WIP data fetched successfully",
                status_code=status.HTTP_200_OK
            )

        except Exception as ex:
            logger.info(f'An Exception has occurred in the overall BM report API due to {str(ex)}')
            return api_response(msg=f'An Exception has occurred: {str(ex)}', status_code=status.HTTP_400_BAD_REQUEST)

class DeptHighAgeingView(APIView):
    @swagger_auto_schema(
        operation_description='Get department-wise BM report data',
        request_body=openapi.Schema(
            type=openapi.TYPE_OBJECT,
            properties={
                'order_keys': openapi.Schema(
                    type=openapi.TYPE_ARRAY,
                    items=openapi.Schema(type=openapi.TYPE_STRING),
                    description='Array of order keys'
                ),
            },
            
        ),
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No data found"),
            400: openapi.Response(description="Bad request"),
        }
    )
    def put(self,request):
        try:
            order_keys_data = request.data
            today = date.today()
            data_for_dept_ageing = OrderBatchDetails.objects.filter(order_key__in = order_keys_data).values('order_key','item_code','batch_no','date_of_posting')
            logger.info("High ageing details for the order has been fetched")

            order_keys = [data['order_key'] for data in data_for_dept_ageing]
            order_info_map = {data['order_key'] : data for data in OrderData.objects.filter(order_key__in = order_keys).values('order_id','order_key','item','plant__plant_name','total_qty','line_id')}
            logger.info("order details for the order has been fetched")

            item_codes = [data['item_code'] for data in data_for_dept_ageing]
            item_dept_details = ItemDeptMapping.objects.filter(item_code__in = item_codes).values('item_code','current_dept_id')
            logger.info("Item code wise dept for the order has been fetched")

            dept_ids = [data['current_dept_id'] for data in item_dept_details]
            dept_names = {data['dept_id'] : data['dept_name'] for data in DeptMaster.objects.filter(dept_id__in = dept_ids).values('dept_id','dept_name')}
            logger.info("dept name for the dept id has been fetched")

            item_dept_mapping = {data['item_code'] : data['current_dept_id'] for data in item_dept_details}
            data = []
            for details in data_for_dept_ageing:
                order_key = details['order_key']
                order_info = order_info_map.get(order_key,None)
                line_item = None
                if order_info:
                    line_item = order_info.get('line_id')
                dept = item_dept_mapping.get(details['item_code'],None)
                if details['item_code'] is not None and dept:
                    combined_data = {
                        'oid' : order_info.get('order_id'),
                        'lid' : line_item,
                        'ok' : order_info.get('order_key'),
                        'dept' : dept_names.get(dept,dept),
                        'age' : (today - details['date_of_posting']).days if details['date_of_posting'] else 0,
                        'bn' : details['batch_no']
                    }
                    data.append(combined_data)

            logger.info("High ageing details for the order has been fetched")
            return api_response(data = data,msg='High ageing data has beem fetched successfully',status_code=status.HTTP_200_OK)
        except Exception as ex:
            logger.info(f'An Exception has occurred in high ageing data api due to {str(ex)}')
            return api_response(msg=f'An Exception has occurred in high ageing data API due to {str(ex)}', status_code=status.HTTP_400_BAD_REQUEST)

class UpdateBMReportOrdersView(APIView):

    def get_orders_to_update(self, orders, is_finished, close_type):
        orders_to_update = []
        for order in orders:
            order.is_finished = is_finished
            order.close_type = close_type
            orders_to_update.append(order)
        return orders_to_update

    @swagger_auto_schema(
        operation_description='mark bm report orders closed',
        request_body=openapi.Schema(
            type=openapi.TYPE_OBJECT,
            properties={
                'close_type': openapi.Schema(type=openapi.TYPE_STRING, description="string value (short close or complete close) remove close type parameter during the undo operation"),
                'order_keys': openapi.Schema(
                    type=openapi.TYPE_ARRAY,
                    items=openapi.Schema(
                        type=openapi.TYPE_STRING
                    )
                )
            }
        ),
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )
    def put(self,request):
        try:
            input_params = request.data
            close_type_param = input_params.get('close_type')
            order_keys = input_params.get('order_keys')
            if not order_keys:
                return api_response(msg='order keys are required to update bm report', status_code=status.HTTP_400_BAD_REQUEST)
            is_closed_orders_from_ui = DBRSettings.objects.filter(flag = DBR_Settings.close_orders_from_ui).values_list('value', flat=True).first()
            logger.info("close orders from ui value has been fetched")
            if is_closed_orders_from_ui:
                close_type = None
                overall_bm_report_orders = OverallBMReport.objects.filter(order_key__in = order_keys).all()
                if close_type_param:
                    close_type = CloseTypeMaster.objects.get(close_type_code = close_type_param)
                    orders_to_update = self.get_orders_to_update(overall_bm_report_orders, True, close_type)
                else:
                    orders_to_update = self.get_orders_to_update(overall_bm_report_orders, False, close_type)

                fields_to_update = {
                    'is_finished',
                    'close_type_id'
                }
                with transaction.atomic():
                    OverallBMReport.objects.bulk_update(orders_to_update, fields_to_update)
                    logger.info("orders details updated successfully")
                    return api_response(msg='orders from ui closed successfully',status_code=status.HTTP_200_OK)
            else:
                return api_response(msg='Close orders from UI is not enabled',status_code=status.HTTP_400_BAD_REQUEST)
        except Exception as ex:
            logger.info(f'An Exception has occurred in close bm report order due to {str(ex)}')
            return api_response(msg=f'An Exception has occurred in close bm report order API due to {str(ex)}', status_code=status.HTTP_400_BAD_REQUEST)


class UpdateOrderWIPDataView(APIView):
    @swagger_auto_schema(
        operation_description='Update order WIP data',
        manual_parameters=[
            openapi.Parameter(
                "unscheduled",
                openapi.IN_QUERY,
                description="Set to true to include unscheduled orders",
                type=openapi.TYPE_INTEGER,
            )
        ],
        request_body=openapi.Schema(
            type=openapi.TYPE_ARRAY,
            items=openapi.Schema(
                type=openapi.TYPE_STRING,
                description="Array of order keys to update"
            ),
            description="Array of order keys to update",      
        )
    )
    def put(self, request):
        try:
            if(request.POST):
                order_keys = request.POST.get('order_keys')
            else:
                order_keys = request.data.get('order_keys')
            Bom_active_flag = "BOMActive"
            unscheduled = request.GET.get('unscheduled')
            unscheduled_param = bool(int(unscheduled)) if unscheduled else False
            if not order_keys:
                return api_response(msg='Order keys are required', status_code=status.HTTP_400_BAD_REQUEST)
            with transaction.atomic():
                Order_WIPDetails.objects.filter(order__in=order_keys).delete()
                if unscheduled_param:
                    return api_response(msg="Order WIP details have been deleted for the unscheduled order", status_code=status.HTTP_200_OK)
                else:
                    bom_active = DBRSettings.objects.get(flag = Bom_active_flag).value
                    order_data_instances = OrderData.objects.filter(order_key__in=order_keys)
                    order_data_instance_map = {order.order_key : order for order in order_data_instances}
                    ccr_data_instances = CCRMaster.objects.all()
                    ccr_instance_map = {ccr_instance.ccr_id : ccr_instance for ccr_instance in ccr_data_instances}
                    route_ids = [order.route for order in order_data_instances]
                    route_details_instances = RouteDetails.objects.filter(route_id__in=route_ids)
                    batchwise_component_allocation = BatchwiseComponentAllocation.objects.filter(order_id__in = [order.order_id for order in order_data_instances] , line_item__in = [order.line_id for order in order_data_instances])
                    item_dept_mapping = ItemDeptMapping.objects.all()
                    item_dept_mapping_map = {item_dept.current_dept_id : item_dept for item_dept in item_dept_mapping}
                    order_wip_data_to_be_created = [ ]
                    for order_key in order_keys:
                        order_instance = order_data_instance_map.get(order_key)
                        if not order_instance:
                            return api_response(msg=f'Order is not found with order key {str(order_key)}',status_code=status.HTTP_400_BAD_REQUEST)
                        actual_release_date = order_instance.actual_released_date
                        route_detail_instance_with_ccrs = route_details_instances.filter(route = order_instance.route)
                        if int(bom_active) == 1 or bom_active == 'True':
                            batchwise_component_allocation_of_order = batchwise_component_allocation.filter(order_id = order_instance.order_id, line_item = order_instance.line_id)
                            for route_detail_ccr in route_detail_instance_with_ccrs:
                                ccr = route_detail_ccr.ccr.ccr_id
                                ccr_instance = ccr_instance_map.get(ccr)
                                if not ccr_instance:
                                    continue
                                ccr_dept = ccr_instance.dept
                                item_code_instance = item_dept_mapping_map.get(ccr_dept.dept_id)
                                item_code = item_code_instance.item_code if item_code_instance else None
                                if not item_code:
                                    continue
                                batchwise_component_to_be_considered = batchwise_component_allocation_of_order.filter(parent_code = item_code)
                                total_values = batchwise_component_to_be_considered.aggregate(
                                    total_stock_in_qc=Sum('stock_in_qc'),
                                    total_stock_in_transit=Sum('stock_in_transit'),
                                    total_order_remaining=Sum('order_remaining'),
                                )
                                total_stock_in_qc = total_values['total_stock_in_qc'] or 0
                                total_stock_in_transit = total_values['total_stock_in_transit'] or 0
                                total_order_remaining = total_values['total_order_remaining'] or 0
                                order_wip_data_to_be_created.append(
                                    Order_WIPDetails(
                                        order = order_instance,
                                        item_code  = item_code,
                                        wip_on_hand = total_stock_in_qc+total_stock_in_transit,
                                        dept = ccr_dept,
                                        mfg_balance = total_order_remaining,
                                        dispatch_balance = order_instance.total_qty,
                                        elapsed_days = 0,
                                        exited_on = None,
                                        entered_on = date.today() if order_instance.is_rm_released and actual_release_date == date.today() else None
                                    )       
                                )
                        else:
                            item_code  =  order_instance.item.item_code
                            for route_detail_ccr in route_detail_instance_with_ccrs:
                                ccr = route_detail_ccr.ccr.ccr_id
                                ccr_instance = ccr_instance_map.get(ccr)
                                if not ccr_instance:
                                    continue
                                ccr_dept = ccr_instance.dept
                                order_wip_data_to_be_created.append(
                                    Order_WIPDetails(
                                        order = order_instance,
                                        item_code  = item_code,
                                        wip_on_hand = 0,
                                        dept = ccr_dept,
                                        mfg_balance = order_instance.pending_ccr_qty,
                                        dispatch_balance = order_instance.total_qty,
                                        elapsed_days = 0,
                                        exited_on = None,
                                        entered_on = date.today() if order_instance.is_rm_released and actual_release_date == date.today() else None
                                    )       
                                )
                    if order_wip_data_to_be_created:
                        Order_WIPDetails.objects.bulk_create(order_wip_data_to_be_created)
                        return api_response(msg="Order WIP details have been updated successfully", status_code=status.HTTP_200_OK)
                    else:
                        return api_response(msg="No order WIP details to update", status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.info(f'An Exception has occurred in update order wip data due to {str(e)}')
            return api_response(msg=f'An Exception has occurred in update order wip data API due to {str(e)}', status_code=status.HTTP_400_BAD_REQUEST)


class BomLevelExplosionForExcelExportView(APIView):
    @swagger_auto_schema(
    operation_description='DDQ - Get level wise Data for production batchwise component allocation for excel export',
    request_body = openapi.Schema(
        type=openapi.TYPE_OBJECT,
        required=["oid", "lid"],
        properties={
            "oid": openapi.Schema(
                type=openapi.TYPE_ARRAY,
                items=openapi.Items(type=openapi.TYPE_STRING),
                description="order id"
            ),
            "lid": openapi.Schema(
                type=openapi.TYPE_ARRAY,
                items=openapi.Items(type=openapi.TYPE_STRING),
                description="line id"
            ),
        },
    ))
    def add_child_to_parent(self, parent_list, parent_code, child_data):
        for item in parent_list:
            if item['rmc'] == parent_code:
                item['child'].append(child_data)
                return True
            if self.add_child_to_parent(item['child'], parent_code, child_data):
                return True
        return False

    def flatten_hierarchy(self, node, hierarchy, flattened_list):
        new_hierarchy = hierarchy + [node['rmc']]
        flattened_list.append({
            'path': new_hierarchy,
            
                'rmc': node['rmc'],
                'id': node['id'],
                
                'qty': node['qty'],
                'soh': node['soh'],
                'wip': node['wip'],
                'gap': node['gap'],
            
        })
        for child in node['child']:
            self.flatten_hierarchy(child, new_hierarchy, flattened_list)

    def post(self, request):
        try:
            order_ids = request.data.get('oids')
            line_ids = request.data.get('lids')
            if not order_ids or not line_ids:
                return api_response(msg='The order id and line id cannot be null')

            level_wise_component_allocation = BatchwiseProductionComponentAllocation.objects.filter(
                order_id__in=order_ids, line_item__in=line_ids).values(
                'srl_no', 'order_id', 'line_item', 'item_code', 'plant_code', 'parent_code', 'bom_level',
                'order_qty', 'stock_on_hand', 'stock_in_qc', 'stock_in_transit', 'order_remaining',
                'identifier', 'simulated_qty', 'open_po', 'item_srl_no'
            )

            if not level_wise_component_allocation:
                return api_response(msg='The explosion data for this order is not available',status_code=status.HTTP_200_OK)

            item_descriptions = {order['item_code']: order['item_description'] for order in ItemMaster.objects.filter(
                item_code__in=[order['item_code'] for order in level_wise_component_allocation]).values()}

            rm_allocated = {}
            for order in level_wise_component_allocation:
                rm_key = (order['order_id'], order['line_item'])
                if rm_key not in rm_allocated:
                    rm_allocated[rm_key] = {}
                key = (order['order_id'], order['line_item'], order['item_code'])
                if key not in rm_allocated[rm_key] and order['bom_level'] == 1:
                    rm_allocated[rm_key][key] = {}
                if order['bom_level'] == 1:
                    rm_allocated[rm_key][key] = {
                        'rmc': order['item_code'],
                        'id': item_descriptions.get(order['item_code']),
                        'bl': order['bom_level'] - 1,
                        'qty': order['order_qty'],
                        'soh': order['stock_on_hand'],
                        'wip': order['stock_in_qc'] + order['stock_in_transit'],
                        'gap': order['order_qty'] - (order['stock_on_hand'] + order['stock_in_qc'] + order['stock_in_transit']),
                        'child': []
                    }
                else:
                    parent_found = False
                    # Check top level
                    for parent_item_key, parent_item_data in rm_allocated[rm_key].items():
                        if parent_item_key[2] == order['parent_code']:
                            if 'child' not in parent_item_data:
                                parent_item_data['child'] = []
                            parent_item_data['child'].append({
                                'rmc': order['item_code'],
                                'id': item_descriptions.get(order['item_code']),
                                'bl': order['bom_level'] - 1,
                                'qty': order['order_qty'],
                                'soh': order['stock_on_hand'],
                                'wip': order['stock_in_qc'] + order['stock_in_transit'],
                                'gap': order['order_qty'] - (order['stock_on_hand'] + order['stock_in_qc'] + order['stock_in_transit']),
                                'child': []
                            })
                            parent_found = True
                            break

                    # Handle nested children if parent not found at the top level
                    if not parent_found:
                        for parent_item_key, parent_item_data in rm_allocated[rm_key].items():
                            if self.add_child_to_parent(parent_item_data['child'], order['parent_code'], {
                                'rmc': order['item_code'],
                                'id': item_descriptions.get(order['item_code']),
                                'bl': order['bom_level'] - 1,
                                'qty': order['order_qty'],
                                'soh': order['stock_on_hand'],
                                'wip': order['stock_in_qc'] + order['stock_in_transit'],
                                'gap': order['order_qty'] - (order['stock_on_hand'] + order['stock_in_qc'] + order['stock_in_transit']),
                                'child': []
                            }):
                                parent_found = True
                                break

            heriarchical_data_for_all_orders = {}
            for rm_key, rm_data in rm_allocated.items():
                heriarchical_data = []
                for key, value in rm_data.items():
                    self.flatten_hierarchy(value, [], heriarchical_data)
                heriarchical_data_for_all_orders[rm_key] = heriarchical_data
            return api_response(data=heriarchical_data_for_all_orders, msg='Data has been fetched successfully', status_code=status.HTTP_200_OK)

        except Exception as ex:
            logger.error(f'There has been an exception in fetching the level wise data due to {str(ex)}')
            return api_response(msg=f'There has been an exception in fetching the level wise data due to {str(ex)}', status_code=status.HTTP_400_BAD_REQUEST)


class CalculateFOLBasedDueDateView(APIView):

    # Define the schema for a single CCR detail
    ccr_detail_schema = openapi.Schema(
        type=openapi.TYPE_OBJECT,
        properties={
            'ccrid': openapi.Schema(type=openapi.TYPE_INTEGER, example=38),
            'ccrgrp': openapi.Schema(type=openapi.TYPE_INTEGER, example=1),
            'pcQty': openapi.Schema(type=openapi.TYPE_INTEGER, example=0),
            'pos':   openapi.Schema(type=openapi.TYPE_STRING,  example="1"),
            'ol':    openapi.Schema(type=openapi.TYPE_INTEGER, example=0),
        },
        required=['ccrid', 'ccrgrp', 'pcQty', 'pos', 'ol']
    )

    # Define the schema for a single order entry
    order_schema = openapi.Schema(
        type=openapi.TYPE_OBJECT,
        properties={
            'route':      openapi.Schema(type=openapi.TYPE_STRING,
                                        example="Rapid - (01)/Carousell - (01)"),
            'ok':         openapi.Schema(type=openapi.TYPE_STRING,
                                        example="P000946_P000946"),
            'ccrdetails': openapi.Schema(
                type=openapi.TYPE_ARRAY,
                items=ccr_detail_schema
            ),
        },
        required=['route', 'ok', 'ccrdetails']
    )

    # Define the top‐level schema for routeData
    route_data_schema = openapi.Schema(
        type=openapi.TYPE_OBJECT,
        properties={
            'routeData': openapi.Schema(
                type=openapi.TYPE_OBJECT,
                properties={
                    'orders': openapi.Schema(
                        type=openapi.TYPE_ARRAY,
                        items=order_schema
                    )
                },
                required=['orders']
            )
        },
        required=['routeData']
    )
    
    @swagger_auto_schema(
        operation_description="FOL based due date calculation based on new route assignment",
        request_body=route_data_schema,
    )
    
    def post(self, request):
        try:
            route_orders = request.data.get('routeData')
            order_details = route_orders['orders']

            # This code will be used in phase-2

            '''
            new_route_ccr_ids = [item['ccrid'] for item in order_details[0]['ccrdetails']]
            ccr_details = {item['ccrid']: {'ccrgrp': item['ccrgrp'], 'pos': item['pos'], 'pcqty': item['pcQty'], 'ol': item['ol']} for item in order_details[0]['ccrdetails']}
           
            # assumption : order_key is unique
            order_data = OrderData.objects.select_related('item__item_type').get(order_key = order_details[0]['ok'])

            ccr_errors, valid_ccrs, ccr_details = validate_ccr_mappings(new_route_ccr_ids, order_data.item.item_type.item_type_id, ccr_details)

            # pending_ccr_qty_errors, pending_ccr_qty_details = get_pending_ccr_qty(order_data.order_key, new_route_ccr_ids)
            fol_data_errors, fol_data = get_fol_data_by_ccrids(new_route_ccr_ids)
            error_list = ccr_processing_errors(ccr_errors, fol_data_errors)
            if error_list:
                return api_response(msg=f'An Exception has occurred while processing ccr details', error = error_list,  status_code=status.HTTP_400_BAD_REQUEST)
            order_ccr_data = {}
            for ccrid in new_route_ccr_ids:
                order_ccr_data[ccrid] = {
                    'ccr' : ccrid,
                    'ccrn' : ccr_details[ccrid]['ccrn'],
                    'ccrgrp' : ccr_details[ccrid]['ccrgrp'],
                    'ol' : math.ceil(ccr_details[ccrid]['tt'] * ccr_details[ccrid]['pcqty']),
                    'pos' : ccr_details[ccrid]['pos'],
                    'pcqty' : ccr_details[ccrid]['pcqty'],
                    'folSpan' : (math.ceil((fol_data[ccrid]['fol_in_days'] * ccr_details[ccrid]['working_hrs_per_day'] * 60) + fol_data[ccrid]['occupied_qty_in_mins'])) / (ccr_details[ccrid]['working_hrs_per_day'] * 60)
                }
            max_fol_span_obj = max(order_ccr_data.values(), key=lambda x: x['folSpan'])
            working_calendar_error, latest_working_day_lno = get_latest_working_day_lno(max_fol_span_obj['ccr'], order_data.plant.plant_id)
            if working_calendar_error:
                return api_response(msg=f'An Exception has occurred while processing working calendar details', error = error_list,  status_code=status.HTTP_400_BAD_REQUEST)
            
            buffer_data_errors, order_buffer_data = get_order_buffer_data(order_data.order_key)
            if buffer_data_errors:
                return api_response(msg=f'An Exception has occurred while processing order buffer details', error = error_list,  status_code=status.HTTP_400_BAD_REQUEST)

            #  Math.ceil(latestWorkingDayLno + maxFolSpan.folSpan + (residualBuffer * prodBufferSize)) - 1
            fol_due_date_index = math.ceil(latest_working_day_lno + max_fol_span_obj['folSpan'] + (ccr_details[max_fol_span_obj['ccr']]['res_buff'] * order_buffer_data['prod'])) - 1

            fol_due_date_lno = DailyWorkingCalendar.objects.filter(
                lno=fol_due_date_index,
                ccr__ccr_id=max_fol_span_obj['ccr'],
                plant__plant_id=order_data.plant.plant_id
            ).first()
            fol_due_date = fol_due_date_lno.working_date
            customer_expected_date = ProjectionOrder.objects.filter(order_id=order_data.order_id).values_list('customer_expected_date', flat=True).first()
            fol_data_to_be_created = get_fol_data(order_data, ccr_details, order_buffer_data, valid_ccrs)
            
            expected_columns = [
                'fol_end_date',
                'fol_in_days',
                'stpl_in_days',
                'ccr_id',
                'occupied_qty_in_units',
                'occupied_qty_in_mins'
            ]
            
            fol_df = pd.DataFrame([{
                'fol_end_date': fol.fol_end_date,
                'fol_in_days': fol.fol_in_days,
                'stpl_in_days': fol.stpl_in_days,
                'ccr_id': fol.ccr.ccr_id,
                'occupied_qty_in_units': fol.occupied_qty_in_units,
                'occupied_qty_in_mins': fol.occupied_qty_in_mins
            } for fol in fol_data_to_be_created], columns=expected_columns)

            # route_details = RouteDetails.objects.filter(route__route_id__in = order_details[0]['rid']).values('route__route_id','ccr','ccr__ccr_code','ccr__ccr_name','ccr__cumulative_wip_limit')
            # fol_data = FOL_Data.objects.filter(ccr__in = [data['ccr'] for data in route_details]).values('ccr','ccr__ccr_code','ccr__ccr_name','fol_end_date','stpl_in_days')

            # Convert queryset of ccr_details to DataFrame
            ccr_data_for_route = CCRMaster.objects.filter(ccr_id__in = new_route_ccr_ids).values('ccr_id', 'ccr_code','ccr_name','cumulative_wip_limit')
            route_df = pd.DataFrame(list(ccr_data_for_route))

            # Merge FOL data with CCR details using CCR ID as key
            merged = fol_df.merge(route_df, how='left', on='ccr_id', suffixes=('', '_route'))

            # Replace missing WIP values with 0
            merged['stpl_in_days'] = merged['stpl_in_days'].fillna(0)

            # Define expected columns for final DataFrame
            expected_graph_data_columns = ['ccr_code', 'limit', 'ccr_n', 'wip']

            # Clean and reshape data for graph consumption
            if not merged.empty and 'ccr_code' in merged.columns:
                clean_graph_data = (
                    merged.drop_duplicates(subset='ccr_code', keep='first')
                    .set_index('ccr_code')
                    .rename(columns={
                        'cumulative_wip_limit': 'limit',
                        'ccr_name': 'ccr_n',
                        'stpl_in_days': 'wip'
                    })[expected_graph_data_columns]
                )
            else:
                # Create empty DataFrame with expected columns
                clean_graph_data = pd.DataFrame(columns=expected_graph_data_columns).set_index('ccr_code')

            ccr_release_capacity = clean_graph_data.to_dict(orient='index')

            # response['due_date'] = {
            #     'foldd' : fol_due_date,
            #     'crdd' : customer_expected_date
            # }
            # response['graph_data'] = ccr_release_capacity
            '''

            ccr_fol_gap, ccr_order_load = get_ccr_fol_gap(order_details[0]['rid'], order_details[0]['ccrdetails'], order_details[0]['ok'])
            response = {}
            response['ccr_fol_gap'] = ccr_fol_gap
            response['ccr_order_load'] = ccr_order_load
            return api_response(msg='Fol gap calculated based on new route successfully', data=response, status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f'Exception has occurred due to {str(e)}')
            return api_response({'msg': f'Exception has occurred in the Fol gap calculation view, due to {str(e)}'}, status_code=status.HTTP_500_INTERNAL_SERVER_ERROR)

