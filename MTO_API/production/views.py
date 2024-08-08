from functools import reduce
from operator import and_, or_
from mto_app.models import BatchwiseOrderAllocation, BatchwiseProductionComponentAllocation, BatchwiseProductionOrderAllocation, BatchwiseProductionSimulationComponentAllocation, CCRMaster, CalculateBOMRequirement, CalculateProductionBOMRequirement, EcoStock, ExcludedOrders, FOL_Data, CCRItemTypeMapping, BufferItemTypeMapping, MTAStockData, OrderData, OrderBufferMapping ,DDQChangesLog, OrderHistory,BatchwiseComponentAllocation,ComputedOrderAttributes,BufferMaster,RouteMaster, SimulationConfiguration, LineCCRDetails,CCRGroupMaster,RouteDetails,ItemMaster,DailyWorkingCalendar,ItemDeptMapping,MasterItemProductionBatchsize,Order_WIPDetails
import logging
from drf_yasg.utils import swagger_auto_schema
from rest_framework.views import APIView
from rest_framework import status
from drf_yasg import openapi
from mto_app.common.commonfunctions import api_response, CustomPagination, color_mapping, filter_order_data_by_params
from django.db.models import Q, F,Count, Sum,Case,When,IntegerField
from datetime import date,timedelta,datetime
from django.db import transaction
from mto_app.common.commonfunctions import fetch_leaf_nodes
from collections import defaultdict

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

            for data in request.data:
                user_name = data.get('unm')
                isUnScheduled = data.get('isUnSch')
                orders_to_be_rescheduled = data.get('ordData', [])
            logger.info('Read parameters for API')

            if not isinstance(orders_to_be_rescheduled, list):
                return api_response({"error": "Expected a list of JSON objects"}, status=status.HTTP_400_BAD_REQUEST)

            order_key_list = [order['ok'] for order in orders_to_be_rescheduled]
            order_data_instances = OrderData.objects.filter(order_key__in=order_key_list).prefetch_related()
            logger.info('Order key list formed and fetched corresponding orderData instances')

            orders_to_update = []
            orders_log_instances = []

            if isUnScheduled: #Unschedule Orders
                logger.info('Unscheduling Orders started')

                # Fetch buffer details for orders
                order_buffer_data_instances = OrderBufferMapping.objects.filter(order__in = order_key_list)
                logger.info('Fetched buffer details for orders')

                # collect order data for updating buffer dates
                order_buffer_date_to_update = []
                for order in order_buffer_data_instances:
                    order.buffer_date = None
                    order_buffer_date_to_update.append(order)
                logger.info('collected order buffer date data to be updated')

                #create orderKey and reason dict
                order_reason_dict = {order['ok']:order['r'] for order in orders_to_be_rescheduled}
                logger.info('Order key and reason dictionary created')

                #loop thorugh order_data_instances
                for order in order_data_instances:
                    #get DDQ chnage log data first as later due date is assigned to none and change log requires org DD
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
                    order.is_rm_released = False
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
                                        'pending_qty',
                                        'pending_ccr_qty',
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
                    DDQChangesLog.objects.bulk_create(orders_log_instances)
                    logger.info('Unschedule data updated in Order Data table and log data inserted')

            else: #Overwrite DD
                logger.info('Overwrite order Due Date started')
                order_requestData_dict = {order['ok']:{ 'dd':order['dd'], 'r':order['r']} for order in orders_to_be_rescheduled}

                for order in order_data_instances:
                    key = order.order_key
                    requestData =  order_requestData_dict.get(key)

                    #get DDQ chnage log data first as later due date is assigned to new dd and change log requires org DD
                    order_log_instance = DDQChangesLog(order=order,org_due_date=order.due_date,is_unscheduled=False,is_due_date_changed=True,user_name=user_name, updated_on = datetime.now(), reason = requestData['r'])
                    orders_log_instances.append(order_log_instance)

                    #assign new due date in Order Data and push order to array
                    order.due_date = requestData['dd']
                    orders_to_update.append(order)

                with transaction.atomic():
                    OrderData.objects.bulk_update(orders_to_update, ['due_date'])
                    DDQChangesLog.objects.bulk_create(orders_log_instances)
                    logger.info('New due dates updated in Order Data table and log data inserted')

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
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No data Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )

    def get(self, request):
        try:
            print('Get Order Rescheduling data view processing started')

            # Fetch all schedules orders
            scheduledOrders =  OrderData.objects.filter(due_date__isnull = False).prefetch_related('route').annotate(oid=F('order_id'), lid=F('line_id') ,dd=F('due_date'), rnm=F('route__route_name'), odk=F('order_key')).values('oid','lid','odk','dd','rnm').order_by('odk')
            logger.info('All scheduled orders fetched')
            #prepare order key list
            order_key_list = [order['odk'] for order in scheduledOrders]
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
            response_data = []
            for order in scheduledOrders:
                if len(order_id_buffer_map) > 0:
                    order.update(order_id_buffer_map.get(order['odk']))
                response_data.append(order)
            logger.info('Response data for Get Order Rescheduling view created')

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
            ccr_data =  CCRMaster.objects.all().prefetch_related('ccr_group').prefetch_related('plant').prefetch_related('dept').values('ccr_id','ccr_code','ccr_name','ccr_group_id','ccr_group__ccr_group_name','plant_id','dept_id','plant__plant_name','dept__dept_name')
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

            paginator = CustomPagination()
            paginated_response_data = paginator.paginate_queryset(response_data, request)

            logger.info("Returning the paginated response for Enquiry response view")
            return paginator.get_paginated_response(paginated_response_data, msg="Enquiry response data fetched successfully", status_code=status.HTTP_200_OK)

        except Exception as ex:
            logger.error(f"Exception occurred in Enquiry Response View: {str(ex)}")
            return api_response(error=f"Object does not exist: {str(ex)}", status_code=status.HTTP_400_BAD_REQUEST)

# Get BM Trend API
class BMTrendDataView(APIView):
    def get(self,request):
        default_horizon = 90
        if request.GET:
            return api_response(msg="The request is not authorised",status_code=status.HTTP_401_UNAUTHORIZED)
        try:
            ninety_days_back_date = date.today() - timedelta(days = default_horizon)
            distinct_orders = OrderHistory.objects.filter(run_date__gte = ninety_days_back_date).values('order_id','line_id','color','run_date').distinct().order_by('run_date')
            logger.info('Distinct orders have been fetched for previous 90 days from orderhistory')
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
        ],
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No data Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )
    def get(self, request):
        try:
            filter_data = request.data
            isFetchOnlyUnScheduledOrders = request.GET.get('unSch')
            isFetchOnlyUnScheduledOrders = bool(int(isFetchOnlyUnScheduledOrders)) if isFetchOnlyUnScheduledOrders is not None else False
            if isFetchOnlyUnScheduledOrders:
                filter_condition = {'due_date__isnull': True}
            else:
                filter_condition = {}
            orders_for_scheduling = OrderData.objects.filter(**filter_condition).values(
                'order_id', 'line_id', 'order_key', 'item__attributes', 'item__item_code',
                'item__item_description', 'item__item_type__item_type','item__item_type__item_type_id', 'total_qty',
                'pending_qty', 'pending_ccr_qty', 'plant__plant_id', 'plant__plant_name',
                'dept__dept_id', 'dept__dept_name', 'customer__cust_code',
                'customer__attribute', 'customer__cust_name', 'market_based_order_type',
                'route__route_code', 'route__route_id', 'route__route_name', 'expected_due_date',
                'order_value', 'ccr__ccr_id', 'ccr__ccr_code', 'ccr__ccr_name', 'ccr__capacity_per_day',
                'computed_dd'
            ).order_by('expected_due_date', 'order_id')
            logger.info('Fetched the orders for scheduling')

            orders_for_scheduling = filter_order_data_by_params(orders_for_scheduling, filter_data)

            order_keys = [order['order_key'] for order in orders_for_scheduling]
            buffer_data = OrderBufferMapping.objects.filter(order__in=order_keys).values(
                'order', 'buffer', 'buffer__buffer_size', 'buffer__buffer_type__buffer_type', 'buffer__buffer_code')
            logger.info('Fetched buffer data for the orders')
            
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
                    'childs': []
                }
                data.append(combined_data)
            logger.info('Response data created')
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
            level_wise_component_allocation = BatchwiseProductionComponentAllocation.objects.filter(order_id = order_id,line_item = line_id).values(
                    'srl_no', 'order_id', 'line_item', 'item_code', 'plant_code', 'parent_code', 'bom_level',
                    'order_qty', 'stock_on_hand', 'stock_in_qc', 'stock_in_transit', 'order_remaining',
                    'identifier', 'simulated_qty', 'open_PO', 'item_srl_no'
                )
            logger.info('component allocations for the orders has been fetched')

            item_descriptions = {order['item_code'] : order['item_description'] for order in ItemMaster.objects.filter(item_code__in = [order['item_code'] for order in level_wise_component_allocation]).values()}
            logger.info('Fetched item description for the allocated components')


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


class DDQBRCEAssignmentView(APIView):#DDQ buffer route CCR Load and Estimated DD updation in DB
    @swagger_auto_schema(
        operation_description='Assignment of buffer , route , FOL/STPL and Estimated DD',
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
                assign_buffer_view = AssignBufferView()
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


class AssignBufferView(APIView):
    @swagger_auto_schema(
    operation_description="DDQ - Assign buffer to orders",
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
                        'proc_id': openapi.Schema(type=openapi.TYPE_INTEGER, description='procurement buffer id')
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

            orders = OrderData.objects.filter(order_key__in=order_keys)
            logger.info('orders from OrderData table fetched for buffer assignment')
            orders_dict = {order.order_key: order for order in orders}
            logger.info('order key and order data dictionary formed')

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

            for data in order_data:
                order_key = data['ok']
                prod_id = data.get('prod_id')
                proc_id = data.get('proc_id')

                order = orders_dict.get(order_key)
                if not order:
                    logger.error(f'Order with key {order_key} does not exist.')
                    continue


                if prod_id:
                    buffer = buffers_dict.get(prod_id)
                    if buffer and buffer.buffer_type.buffer_type.lower() == 'prod':
                        mapping_key = (order_key, buffer.buffer_type.buffer_type_id)
                        if mapping_key in buffer_order_mapping_dict:
                            buffer_order_mapping_dict[mapping_key].buffer = buffer
                            order_buffer_mapping_to_update.append(buffer_order_mapping_dict[mapping_key])
                        else:
                            order_buffer_mapping_to_create.append(OrderBufferMapping(order=order, buffer=buffer))


                if proc_id:
                    buffer = buffers_dict.get(proc_id)
                    if buffer and buffer.buffer_type.buffer_type.lower() == 'proc':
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

            return api_response(msg='Buffer for selected orders updated successfully', status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f'Exception has occurred due to {str(e)}')
            return api_response(msg=f'The exception has occurred in the assign buffer view due to {str(e)}', status_code=status.HTTP_500_INTERNAL_SERVER_ERROR)

class AssignRouteView(APIView):
    @swagger_auto_schema(
        operation_description="DDQ - Assign buffer to orders",
        request_body=openapi.Schema(
            type=openapi.TYPE_OBJECT,
            properties={
                'routeData': openapi.Schema(
                    type=openapi.TYPE_OBJECT,
                    properties={
                        'route': openapi.Schema(type=openapi.TYPE_STRING, description='Route value'),
                        'orders': openapi.Schema(
                            type=openapi.TYPE_ARRAY,
                            items=openapi.Schema(
                                type=openapi.TYPE_OBJECT,
                                properties={
                                    'oid' : openapi.Schema(type=openapi.TYPE_STRING,description='order id'),
                                    'pcQty' : openapi.Schema(type=openapi.TYPE_INTEGER,description='pending order quanitiy'),
                                    'ccrdetails': openapi.Schema(
                                    type=openapi.TYPE_ARRAY,
                                    items=openapi.Schema(
                                        type=openapi.TYPE_OBJECT,
                                        properties={
                                            'ccrid': openapi.Schema(type=openapi.TYPE_INTEGER, description='ccr id'),
                                            'ol': openapi.Schema(type=openapi.TYPE_STRING, description='Order load'),
                                        },
                                    ),
                                    description='List of ccr details'
                                ),
                                },
                            ),
                        ),
                        'routeDetails' : openapi.Schema(
                            type=openapi.TYPE_ARRAY,
                            items=openapi.Schema(
                                        type=openapi.TYPE_OBJECT,
                                        properties={
                                'ccrid' : openapi.Schema(type=openapi.TYPE_INTEGER,description='ccr ids'),
                                'ccrgrp' : openapi.Schema(type=openapi.TYPE_INTEGER,description='ccr group'),
                                'pos' : openapi.Schema(type=openapi.TYPE_STRING,description='position of ccr')
                            }
                        )
                        ),
                    },
                    required=['route', 'orders','routeDetails']
                ),
            },
            required=['routeData']
        )
    )
    def put(self, request):
        try:
            route_orders = request.data.get('routeData')
            route_name_data = route_orders['route']
            order_data = route_orders['orders']
            route_details_data = route_orders['routeDetails']
            ccr_groups = [data['ccrgrp'] for data in route_details_data]
            order_keys = [order['oid'] for order in order_data]
            ccr_id_set = set()
            for data in order_data:
                ccr_data = data['ccrdetails']
                for details in ccr_data:
                    if details['ccrid'] not in ccr_id_set:
                        ccr_id_set.add(details['ccrid'])
                break
            ccr_ids = list(ccr_id_set)

            if not route_name_data:
                return api_response({'msg': 'The route name cannot be empty or null'}, status_code=status.HTTP_400_BAD_REQUEST)
            if not order_keys:
                return api_response({'msg': 'There should be at least one order to assign the route'}, status_code=status.HTTP_400_BAD_REQUEST)

            route_master_instance, route_master_created = RouteMaster.objects.get_or_create(
                route_name=route_name_data,
                defaults={'route_code': f'r_{RouteMaster.objects.count() + 1}'}
            )
            logger.info('Route data fetched if it exists otherwise created a new route in Route Master')
            
            if route_master_created:
                logger.info(f'Created new route with name: {route_name_data} and code: {route_master_instance.route_code}')

            route_id = route_master_instance.route_id

            # Fetch OrderData instances using order_keys
            order_instances = OrderData.objects.filter(order_key__in=order_keys)
            logger.info('Fetched the order data instances')
            order_instance_dict = {order.order_key: order for order in order_instances}

            ccr_instances = {ccr.ccr_id: ccr for ccr in CCRMaster.objects.filter(ccr_id__in=ccr_ids)}
            logger.info('Fetched the ccr instances')

            orders_to_be_updated = []
            for order in order_instances:
                order.route = route_master_instance
                orders_to_be_updated.append(order)
            logger.info('Data arranged for updation of route')

            ccr_group_instances = CCRGroupMaster.objects.filter(ccr_group_id__in = ccr_groups)
            ccr_group_instance_dict = {data.ccr_group_id : data for data in ccr_group_instances}
            logger.info('Fetched the ccr group instances')

            with transaction.atomic():
                # Update orders
                if orders_to_be_updated:
                    OrderData.objects.bulk_update(orders_to_be_updated, ['route'])
                
                # Delete existing LineCCRDetails records
                LineCCRDetails.objects.filter(order__in=order_instances).delete()
                
                
                # Create new LineCCRDetails records
                new_route_details = []
                new_ccr_details_records = []
                for order in order_data:
                    order_k  = order['oid']
                    order_instance = order_instance_dict.get(order_k)
                    pending_qty = order['pcQty']
                    order_ccr_detail = order['ccrdetails']
                    for ccr in order_ccr_detail:
                        new_ccr_details_records.append(
                            LineCCRDetails(
                                order = order_instance,
                                route = route_master_instance,
                                ccr = ccr_instances.get(ccr['ccrid']),
                                pending_ccr_qty = pending_qty,
                                order_load = ccr['ol']
                            )
                        )
                for data in route_details_data:
                    ccr_group = data['ccrgrp']
                    group_instance = ccr_group_instance_dict.get(ccr_group)
                    new_route_details.append(
                        RouteDetails(
                            route = route_master_instance,
                            ccr = ccr_instances.get(ccr['ccrid']),
                            ccr_grp = group_instance,
                            position = data['pos']
                        )
                    )
                if route_master_created:
                    if new_route_details:
                        RouteDetails.objects.bulk_create(new_route_details)

                if new_ccr_details_records:
                    LineCCRDetails.objects.bulk_create(new_ccr_details_records)

            logger.info('Data entered into the Route Details and Line CCR Details')
            return api_response(msg='The Route has been assigned to the orders', status_code=status.HTTP_200_OK)

        except Exception as e:
            logger.error(f'Exception has occurred due to {str(e)}')
            return api_response({'msg': f'Exception has occurred in the assign route view due to {str(e)}'}, status_code=status.HTTP_500_INTERNAL_SERVER_ERROR)


class AssignDueDateView(APIView):
    # is in progress
    @swagger_auto_schema(
    operation_description='DDQ - Assign Due date to the orders',
    request_body=openapi.Schema(
        type=openapi.TYPE_ARRAY,
        items=openapi.Schema(
            type=openapi.TYPE_OBJECT,
            properties={
                'ok': openapi.Schema(type=openapi.TYPE_STRING, description='order key to update due date'),
                'cdd': openapi.Schema(type=openapi.TYPE_STRING,format='date', description='computed due date'),
                'dd': openapi.Schema(type=openapi.TYPE_STRING, format='date',description='due date to be assigned')
                    },
                required=['ok', 'cdd', 'dd']
                )
            )
        )

    def put(self,request):
        try:
            order_data = request.data
            if not order_data:
                return api_response('The orders and due date cannot be empty',status_code=status.HTTP_400_BAD_REQUEST)

            order_keys = [order['ok'] for order in order_data]
            order_instances = OrderData.objects.filter(order_key__in = order_keys)
            logger.info('Orders has been fetched for which due date has to be assigned')

            # Todays date for updating the scheduled on column
            todays_date = date.today()

            order_info_dict = {order['ok'] : order for order in order_data}
            orders_to_be_updated = []

            for order in order_instances:
                order_key = order.order_key
                post_order_buffer = None
                order_info = order_info_dict.get(order_key)
                computed_dd = datetime.strptime(order_info['cdd'], '%Y-%m-%d').date()
                due_date = datetime.strptime(order_info['dd'], '%Y-%m-%d').date()
                order.computed_dd = computed_dd
                order.due_date = due_date
                if due_date > computed_dd:
                    post_order_buffer = (due_date - computed_dd).days
                order.post_order_buffer_size = post_order_buffer
                order.scheduled_on = todays_date
                orders_to_be_updated.append(order)

            #Fields to be updated
            data_to_be_updated = {
                'computed_dd',
                'post_order_buffer_size',
                'scheduled_on',
                'due_date',
            }

            logger.info('Data processed for due date updation')
            with transaction.atomic():
                OrderData.objects.bulk_update(orders_to_be_updated,data_to_be_updated)
            return api_response(msg=f'The due date has been updated successfully',status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.info(f'An Exception has occurred in the assign due date view due to {str(e)}')
            return api_response(msg=f'An Exception has occurred in the assign due date view due to {str(e)}', status_code=status.HTTP_500_INTERNAL_SERVER_ERROR)


class OrdersAtRiskView(APIView):
    def get(self,request):
        if request.GET:
            return api_response(msg="The request is not authorised",status_code=status.HTTP_401_UNAUTHORIZED)
        try:
            default_no_of_reasons_to_display = 10
            # Fetch impacted orders (orders with red and black color)
            order_details = OrderData.objects.filter(color__in = ['Red','Black']).exclude(major_reason_id__isnull=True, minor_reason_id__isnull=True).values(
                'color', 'bpp', 'plant__plant_name', 'dept__dept_name', 'order_id', 'vf_order_type', 'line_id', 'item_id', 'item__item_description', 'total_qty',
                'major_reason__major_reason_desc', 'minor_reason__minor_reason_desc', 'customer__cust_code', 'customer__cust_name'
            )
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
                    'cn': order['customer__cust_name']
                })
                logger.info('Order at risk fetched successfully')

            reasons_list = list(reasons.values())
            sorted_reasons_list = sorted(reasons_list, key=lambda x : x['ro'] + x['bo'], reverse=True)
            top_ten_reasons = []

            if len(sorted_reasons_list) <= default_no_of_reasons_to_display:
                top_ten_reasons = sorted_reasons_list
            else :
                top_ten_reasons = sorted_reasons_list[:default_no_of_reasons_to_display]

            logger.info('Top 10 reasons fetched successfully')

            response_data = {
                    'r': top_ten_reasons,
                    'g': orders_at_risk
            }
            return api_response(data = response_data,msg='Data fetched successfully',status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.info(f'An Exception has occurred in the order at risk of {str(e)}')
            return api_response(msg=f'An Exception has occurred in the order at risk because of {str(e)}',status_code=status.HTTP_400_BAD_REQUEST)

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
            orders = OrderData.objects.filter(is_rm_released=False).values('order_id', 'line_id', 'item', 'total_qty', 'bpp', 'vf_order_type', 'wh_code')
            logger.info('Fetched Orders data records')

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
                orders = [order for order in orders if (order['order_id'], order['line_id']) not in excluded_orders]
                logger.info('Excluded orders from the order data')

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
            
            # Append eco stock data to orders
            for order in orders:
                item_code = order['item']
                if item_code in eco_stock_dict:
                    order.update(eco_stock_dict[item_code])
                else:
                    order.update({'sih': 0, 'sqc': 0, 'sit': 0, 'plant_code': None, 'identifier': None})

            # Logic to calculate priority of orders
            updated_records = []

            # Fetch all SimulationConfiguration objects
            all_configurations = list(SimulationConfiguration.objects.all())

            # Create separate lists for MTA and MTO orders
            mta_orders = [order for order in orders if order['vf_order_type'] == 'MTA']
            mto_orders = [order for order in orders if order['vf_order_type'] == 'MTO']

            # Fetch all relevant MTA stock data in a single query
            mta_stock_data = MTAStockData.objects.filter(
                sku_code__in=[order['item'] for order in mta_orders],
                wh_code__in=[order['wh_code'] for order in mta_orders]
            ).values('sku_code', 'wh_code', 'virtual_norm', 'norm', 'cbr_days', 'dispatch_color')
            logger.info('Fetched MTA Stock data records')

            mta_stock_dict = defaultdict(list)
            for stock in mta_stock_data:
                mta_stock_dict[(stock['sku_code'], stock['wh_code'])].append(stock)

            # Iterate over MTA orders to apply configurations
            for mta_order in mta_orders:
                mta_stock_orders = mta_stock_dict[(mta_order['item'], mta_order['wh_code'])]

                # Iterate over mta_stock_orders and apply configurations
                for mta_stock in mta_stock_orders:
                    cbr = mta_stock.get('cbr_days')
                    virnorm = mta_stock.get('virtual_norm')
                    norm = mta_stock.get('norm')
                    dc = mta_stock.get('dispatch_color')

                    # Filter configurations for MTA order type
                    applicable_configurations = [config for config in all_configurations if config.vf_ordertype == "MTA"]

                    # Apply Norm Calculation filter
                    if virnorm is not None and norm is not None:
                        if virnorm > norm:
                            applicable_configurations = [config for config in applicable_configurations if config.norm_calc == 'VNgrN']
                        elif virnorm == norm:
                            applicable_configurations = [config for config in applicable_configurations if config.norm_calc == 'VNeqN']

                    # Apply CBR filter
                    if cbr is not None:
                        applicable_configurations = [
                            config for config in applicable_configurations
                            if (config.cbr_min is None or config.cbr_min <= cbr) and
                            (config.cbr_max is None or config.cbr_max > cbr)
                        ]

                    # Apply Dispatch Color filter
                    if dc is not None:
                        applicable_configurations = [config for config in applicable_configurations if dc.lower() in config.dispatch_color.lower()]

                    # Check if any configurations match the criteria
                    if applicable_configurations:
                        priority_value = applicable_configurations[0].priority
                        mta_order['priority'] = priority_value
                        updated_records.append(mta_order)
                        break

            logger.info('Calculated priority of each order')
            # Iterate over MTO orders to apply configurations
            for mto_order in mto_orders:
                bpp = mto_order.get('bpp')

                # Filter configurations for MTO order type
                applicable_configurations = [config for config in all_configurations if config.vf_ordertype == "MTO"]

                # Apply BPP filter to configurations
                if bpp is not None:
                    applicable_configurations = [
                        config for config in applicable_configurations
                        if (config.bpp_min is None or config.bpp_min <= bpp) and
                        (config.bpp_max is None or config.bpp_max > bpp)
                    ]

                # Check if any configurations match the criteria
                if applicable_configurations:
                    priority_value = applicable_configurations[0].priority
                    mto_order['priority'] = priority_value
                    updated_records.append(mto_order)

            # Sort the updated_records by priority
            updated_records.sort(key=lambda x: x['priority'])

            # Prepare BatchwiseProductionOrderAllocation instances
            batchwise_orders = []

            # Delete all existing records in BatchwiseProductionOrderAllocation table
            BatchwiseProductionOrderAllocation.objects.all().delete()
            
            for order in updated_records:
                
                plant_code = order['plant_code'] if order['plant_code'] is not None else "None"

                batchwise_order = BatchwiseProductionOrderAllocation(
                    order_id=order['order_id'],
                    line_item=order['line_id'],
                    item_code=order['item'],
                    plant_code=plant_code,
                    order_qty=order['total_qty'],
                    stock_on_hand=order['sih'],
                    stock_in_qc=order['sqc'],
                    stock_in_transit=order['sit'],
                    order_remaining=order['total_qty'] - order['sih'] - order['sqc'] - order['sit'],
                    identifier=order['identifier'],
                    open_PO=0
                )
                batchwise_orders.append(batchwise_order)
            
            logger.info('Records to the Batchwise Production Order Allocation Table added successfully')

            # Bulk create BatchwiseProductionOrderAllocation instances
            with transaction.atomic():
                BatchwiseProductionOrderAllocation.objects.bulk_create(batchwise_orders, batch_size=1000)

            #Add records to the Calulcate Production BOM Requirement Table
            production_bom_requirements = self.add_bom_requirement(updated_records)

            #Add records to the Batchwise Production Component Allocation/Simulation Table
            final_component_item_codes = self.add_component_allocations(is_simulated,production_bom_requirements)

            logger.info('All records added/updated successfully')
            return api_response(msg='All records added successfully', status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f'Error occurred: {e}')
            return api_response(msg=f'Error occurred: {e}', status_code=status.HTTP_400_BAD_REQUEST)
        
    #Add records to the Calculate Production BOM Requirement Table
    def add_bom_requirement(self, updated_records):
        # Extract order_ids and line_items from batchwise_orders
        batchwise_order_ids = [order['order_id'] for order in updated_records]
        batchwise_line_items = [order['line_id'] for order in updated_records]

        batchwise_order_allocations = BatchwiseOrderAllocation.objects.filter(
            order_id__in=batchwise_order_ids,
            line_item__in=batchwise_line_items
        ).values('order_id', 'line_item', 'item_code', 'order_remaining')

        # Initialize lists to store order_id, line_item, and priority
        matching_orders = []
        non_matching_orders = []

        for order in updated_records:
            order_id = order['order_id']
            line_item = order['line_id']
            expected_order_remaining = order['total_qty'] - order['sih'] - order['sqc'] - order['sit']
            
            # Find the corresponding batchwise_order_allocation
            matching_allocation = next(
                (alloc for alloc in batchwise_order_allocations if alloc['order_id'] == order_id and alloc['line_item'] == line_item), None)
            
            if matching_allocation:
                if matching_allocation['order_remaining'] == expected_order_remaining:
                    matching_orders.append({'order_id': order_id, 'line_item': line_item, 'priority': order['priority'], 'order_remaining': expected_order_remaining})
                else:
                    multiplier = expected_order_remaining/matching_allocation['order_remaining']
                    non_matching_orders.append({'order_id': order_id, 'line_item': line_item, 'priority': order['priority'], 'order_remaining': multiplier})

        # Fetch CalculateBOMRequirement objects for matching_orders and non_matching_orders
        calculate_bom_requirements = CalculateBOMRequirement.objects.filter(
            Q(order_id__in=[order['order_id'] for order in matching_orders + non_matching_orders]) &
            Q(line_item__in=[order['line_item'] for order in matching_orders + non_matching_orders])
        )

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
                    production_bom_requirements.append(production_bom_requirement)

        # Sort production_bom_requirements by priority
        production_bom_requirements.sort(key=lambda x: x.priority)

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
                'plant_code': req.plant_code,
                'priority': req.priority,
                'component_item_code': req.component_item_code,
                'component_requirement': req.component_requirement
            }
            for req in production_bom_requirements
        ]

        # Create a list of Q objects for each pair of item_code and plant_code
        q_list = [
            Q(item_code=detail['component_item_code'], plant_code__plant_code=detail['plant_code'])
            for detail in component_details
        ]

        # Combine all Q objects into a single query using OR
        combined_q = reduce(or_, q_list)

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
            Q(srl_no=detail['srl_no'], order_id=detail['order_id'], line_item=detail['line_item'])
            for detail in component_details
        ]

        # Combine all Q objects into a single query using OR
        batchwise_combined_q = reduce(or_, batchwise_q_list)

        # Fetch data from BatchwiseComponentAllocation records based on order id, line item, and srl no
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
            (detail['order_id'], detail['line_item'], detail['srl_no']): (detail['component_requirement'], detail['priority'])
            for detail in component_details
        }

        for comp_alloc in batchwise_component_allocations:

            # Fetch component_requirement and priority using order_id, line_item, and srl_no
            component_key = (comp_alloc.order_id, comp_alloc.line_item, comp_alloc.srl_no)
            component_requirement, priority = component_requirement_map.get(component_key, (0, None))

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
                open_PO=0,
                item_srl_no=comp_alloc.item_srl_no
            )
            batchwise_comp_alloc_order.priority = priority
            batchwise_comp_alloc_orders.append(batchwise_comp_alloc_order)
        
        # Sort production_bom_requirements by priority
        batchwise_comp_alloc_orders.sort(key=lambda x: x.priority)

        # Bulk create BatchwiseProductionComponentAllocation instances
        with transaction.atomic():
            if is_simulated is True:
                BatchwiseProductionSimulationComponentAllocation.objects.bulk_create(batchwise_comp_alloc_orders, batch_size=1000)
            else:
                BatchwiseProductionComponentAllocation.objects.bulk_create(batchwise_comp_alloc_orders, batch_size=1000)

        logger.info('Records to the Production Component Allocation Table added successfully')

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
                        open_PO=0,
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
         responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No data Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )
    def get(self,request):
        try:
            is_graph_required = request.GET.get('graph')
            graph_data_param = bool(int(is_graph_required)) if is_graph_required is not None else False
            order_data = OrderData.objects.filter(is_rm_released = False,due_date__isnull = False).values('order_id','line_id','order_key','item__item_code','item__item_type','dept__dept_name','due_date','planned_release_date','actual_released_date','order_entry_date','bpp','color','major_reason__major_reason_desc'
            ,'minor_reason__minor_reason_desc','total_qty','pending_qty','pending_ccr_qty','allocated_fg','route','route__route_name','ccr','ccr__ccr_code','customer__cust_name',
            'customer__cust_code','expected_due_date','computed_dd','order_stage','delay_days','pre_order_buffer_size','post_order_buffer_size','market_based_order_type','plant__plant_name').order_by('-bpp','order_id')
            logger.info('Fetched the Order data')
            
            batch_size_for_item_code = MasterItemProductionBatchsize.objects.filter(item_code__in = [data['item__item_code'] for data in order_data]).values('item_code','batch_size')
            item_codes_with_batchsize = {data['item_code']: data['batch_size'] for data in batch_size_for_item_code}

            order_keys = [data['order_key'] for data in order_data] 
            batchwise_production_allocation = Order_WIPDetails.objects.filter(order__in = order_keys).values('order','item_code','wip')
            logger.info('Fetched the BOM level wise order details')
            production_order_keys = [data['order'] for data in batchwise_production_allocation]
            
            item_code_for_dept_mapping = set()
            allocated_rm = {}
            for data in batchwise_production_allocation:
                allocation_key = data['order']
                if allocation_key not in allocated_rm:
                    allocated_rm[allocation_key] = {}
                if data['item_code'] not in allocated_rm[allocation_key] and data['wip']>0:
                    item_code_for_dept_mapping.add(data['item_code'])
                    allocated_rm[allocation_key][data['item_code']] = data['wip'] 
            

            item_dept_mapping_data = ItemDeptMapping.objects.filter(item_code__in = item_code_for_dept_mapping).values('item_code','current_dept_id')
            items_with_dept = {data['item_code'] : data['current_dept_id'] for data in item_dept_mapping_data}
            logger.info('Fetched the dept for items of orders components')

            dept_in_item_dept_mapping = [data['current_dept_id'] for data in item_dept_mapping_data]
            ccr_information = CCRMaster.objects.filter(dept__in = dept_in_item_dept_mapping).values('dept','ccr_id','ccr_code')

            ccrs_in_dept = {}
            for ccr in ccr_information:
                if ccr['dept'] not in ccrs_in_dept:
                    ccrs_in_dept[ccr['dept']] = []
                ccrs_in_dept[ccr['dept']].append(ccr['ccr_code'])


            route_code = [order['route'] for order in order_data]
            route_details = RouteDetails.objects.filter(route__in = route_code).values('route','ccr','ccr__ccr_code','ccr__cumulative_wip_limit')
            logger.info('Fetched the route details')

            filtered_order_data = order_data.filter(order_key__in = production_order_keys)
            wips_for_orders = {}
            for data in filtered_order_data:
                order_key = data['order_key']
                route = data['route']
                route_qs = route_details.filter(route = route)
                ccrs_for_this_orders = [data['ccr__ccr_code'] for data in route_qs] if route_qs else []
                rm_key = data['order_key']
                order_level_explosion_data = allocated_rm.get(rm_key,{})
                if order_level_explosion_data:
                    if order_key not in wips_for_orders:
                        wips_for_orders[order_key] = {}
                    for key,value in order_level_explosion_data.items():
                        dept_for_ccr = items_with_dept.get(key,None)
                        ccr_for_dept = ccrs_in_dept.get(dept_for_ccr,[]) if dept_for_ccr is not None else []
                        for ccr in ccr_for_dept:
                            if ccr in ccrs_for_this_orders:
                                wips_for_orders[order_key][ccr] = value

            logger.info('Fetched the WIP data for orders')

            route_ccr_map = {data['ccr'] : data for data in route_details}
            fol_data = FOL_Data.objects.filter(ccr__in = [data['ccr'] for data in route_details]).values('ccr','ccr__ccr_code','fol_end_date','stpl_in_days')
            logger.info('Fetched the FOl data')
            
            ccr_release_capacity = {}
            for data in fol_data:
                ccr_code = data['ccr__ccr_code']
                if ccr_code not in ccr_release_capacity:
                    ccr_release_capacity[ccr_code] = {}
                fractional_part_of_stpl = (data['stpl_in_days'] - int(data['stpl_in_days']))
                ccr_data = route_ccr_map.get(data['ccr'],{})
                ccr_release_capacity[ccr_code]['ccr_code'] = ccr_data['ccr__ccr_code']
                ccr_release_capacity[ccr_code]['limit'] = ccr_data['ccr__cumulative_wip_limit']
                ccr_release_capacity[ccr_code]['wip'] = ccr_data['ccr__cumulative_wip_limit'] * fractional_part_of_stpl if fractional_part_of_stpl != 0 else ccr_data['ccr__cumulative_wip_limit']
            logger.info('CCR limit and wip released calculated')

            if graph_data_param:
                return api_response(data=ccr_release_capacity, msg='Data for graph', status_code=status.HTTP_200_OK)
            
            
            result = []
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
                        'cl' : order['color'],
                        'mjd' : order['major_reason__major_reason_desc'],
                        'mid' : order['minor_reason__minor_reason_desc'],
                        'bpp' : order['bpp'],
                        

                }
                result.append(combined_data)

            for combined_data in result:
                wip_key = combined_data['ok']
                wip_data = wips_for_orders.get(wip_key,{})
                combined_data['wips'] = wip_data
            logger.info('Dynamic release required data has been generated')
            

            if not graph_data_param:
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
            order_keys = request.data
            if not order_keys:
                return api_response(msg='There must be atleast one order to be updated',status_code=status.HTTP_400_BAD_REQUEST)
            today = date.today()
            order_data = OrderData.objects.filter(order_key__in = order_keys,vf_order_type = 'MTO')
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
            
            return api_response(msg='The orders has been released',status_code=status.HTTP_200_OK)

        except Exception as ex:
            logger.info(f'An Exception has occured during the updation of the order data in dynamic release due to {str(ex)}')
            return api_response(msg=f'An Exception has occured during the updation of the order data in dynamic release due to {str(ex)}',status_code=status.HTTP_400_BAD_REQUEST)