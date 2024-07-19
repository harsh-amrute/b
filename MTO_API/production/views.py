from functools import reduce
from operator import and_
from mto_app.models import CCRMaster, FOL_Data, CCRItemTypeMapping, BufferItemTypeMapping, OrderData, OrderBufferMapping ,DDQChangesLog, OrderHistory,BatchwiseComponentAllocation,ComputedOrderAttributes,BufferMaster,RouteMaster,LineCCRDetails
import logging
from drf_yasg.utils import swagger_auto_schema
from rest_framework.views import APIView
from rest_framework import status
from drf_yasg import openapi
from mto_app.common.commonfunctions import api_response, CustomPagination, color_mapping,filter_order_data_by_params
from django.db.models import Q, F,Count
from datetime import date,timedelta,datetime
from django.db import transaction
from mto_app.common.commonfunctions import fetch_leaf_nodes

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
        orders_for_scheduling = OrderData.objects.filter(**filter_condition).values('order_id','line_id','order_key','item__attributes','item__item_code','item__item_description','item__item_type__item_type','total_qty','pending_qty','pending_ccr_qty','plant__plant_id','plant__plant_name','dept__dept_id','dept__dept_name',
        'customer__cust_code','customer__attribute','customer__cust_name','market_based_order_type','route__route_code','route__route_id','route__route_name','expected_due_date','order_value','ccr__ccr_id','ccr__ccr_code','ccr__ccr_name','ccr__capacity_per_day',
        )
        logger.info('Fetched the orders for scheduling')
        
        orders_for_scheduling = filter_order_data_by_params(orders_for_scheduling,filter_data)

        order_keys = [order['order_key'] for order in orders_for_scheduling]
        line_ids  = [ order['line_id'] for order in orders_for_scheduling]
        order_ids = [ order['order_id'] for order in orders_for_scheduling]
        buffer_data = OrderBufferMapping.objects.filter(order__in = order_keys).values('order','buffer__buffer_size','buffer__buffer_type__buffer_type','buffer__buffer_code')
        logger.info('Fetched buffer data for the orders')

        buffer_code_order_mapping = { (order['order'],(order['buffer__buffer_type__buffer_type']).lower()) : order['buffer__buffer_code'] for order in buffer_data}

        order_buffer_map = {}
        for data in buffer_data:
            if data['order'] not in order_buffer_map:
                order_buffer_map[data['order']] = {}
            buffer_type = data['buffer__buffer_type__buffer_type'].lower()
            order_buffer_map[data['order']][buffer_type] = data['buffer__buffer_size']

        leaf_nodes = fetch_leaf_nodes()
        logger.info('fetched the leaf nodes for the orders')

        batchwise_component_allocation = BatchwiseComponentAllocation.objects.filter(order_id__in = order_ids,line_item__in = line_ids).values(
            'order_id','line_item','item_code','stock_on_hand','stock_in_qc','stock_in_transit','order_remaining','order_qty'
        )
        logger.info('Fetched the component allocation for the RM of the orders')

        # order_attributes = ComputedOrderAttributes.objects.filter(order_id__in = order_keys).values('order_id','attr_data')
        # order_attribute_map = {attr['order_id']: attr['attr_data'] for attr in order_attributes}
        logger.info('Fetched the order attributes for the order to be scheduled')

        item_attribute_map = {}
        customer_attribute_map = {}
        for order in orders_for_scheduling:
            if order['item__item_code'] not in item_attribute_map:
                item_attribute_map[order['item__item_code']] = order['item__attributes']
            if order['customer__cust_code'] not in customer_attribute_map:
                item_attribute_map[order['customer__cust_code']] = order['customer__attribute']

        logger.info('Fetched the Item and Customer attributes for the order to be scheduled')

        rm_allocated = {}
        for data in batchwise_component_allocation:
            rm_key = (data['order_id'],data['line_item'])
            if data['item_code'] in leaf_nodes:
                if rm_key not in rm_allocated:
                    rm_allocated[rm_key] = []
                rm_allocated[rm_key].append({
                    'rmc' : data['item_code'],
                    'qty' : data['order_qty'],
                    'soh' : data['stock_on_hand'],
                    'wip' : data['stock_in_qc'] + data['stock_in_transit'],
                    'gap' : data['order_qty'] - (data['stock_on_hand'] + data['stock_in_qc']+data['stock_in_transit'])
                })

        data = []
        for order in orders_for_scheduling:
            order_key = (order['order_id'],order['line_id'])
            rm_data = rm_allocated.get(order_key)
            buffer_info = order_buffer_map.get(order['order_key'],{})
            buffer_prod_code = buffer_code_order_mapping.get((order['order_key'],'prod'),None)
            buffer_proc_code = buffer_code_order_mapping.get((order['order_key'],'proc'),None)
            combined_data = {
                'oid' : order['order_id'],
                'ok' : order['order_key'],
                'lid' : order['line_id'],
                'itemt' : order['item__item_type__item_type'],
                'mbot' : order['market_based_order_type'],
                'edd' : order['expected_due_date'],
                'in' : order['item__item_code'],
                'oq' : order['total_qty'],
                'dn' : order['dept__dept_name'],
                'pn' : order['plant__plant_name'],
                'cn' : order['customer__cust_name'],
                'prid' : buffer_info.get('prod',None),
                'pcid' : buffer_info.get('proc',None),
                'prodc' : buffer_prod_code,
                'procc' : buffer_proc_code,
                'rid' : order['route__route_id'],
                'rn' : order['route__route_name'],
                'rm' : rm_data
            }
            data.append(combined_data)
        logger.info('Response data created')

        paginator = CustomPagination()
        paginated_response_data = paginator.paginate_queryset(data, request)

        return paginator.get_paginated_response(paginated_response_data, msg="Order data for DDQ fetched successfully", status_code=status.HTTP_200_OK)
     except Exception as ex:
            logger.error(f"Exception occurred while getting orders for scheduling: {str(ex)}")
            return api_response(error=f"Object does not exist: {str(ex)}", status_code=status.HTTP_400_BAD_REQUEST)
    
    
    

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
            buffer_order_mapping_dict = {(mapping.order.order_key, mapping.buffer.buffer_type_id): mapping for mapping in buffer_order_mapping}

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
                        mapping_key = (order_key, buffer.buffer_type_id)
                        if mapping_key in buffer_order_mapping_dict:
                            buffer_order_mapping_dict[mapping_key].buffer = buffer
                            order_buffer_mapping_to_update.append(buffer_order_mapping_dict[mapping_key])
                        else:
                            order_buffer_mapping_to_create.append(OrderBufferMapping(order=order, buffer=buffer))


                if proc_id:
                    buffer = buffers_dict.get(proc_id)
                    if buffer and buffer.buffer_type.buffer_type.lower() == 'proc':
                        mapping_key = (order_key, buffer.buffer_type_id)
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
                    },
                    required=['route', 'orders']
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
            order_instance_dict = {order.order_key: order for order in order_instances}
            ccr_instances = {ccr.ccr_id: ccr for ccr in CCRMaster.objects.filter(ccr_id__in=ccr_ids)}
            orders_to_be_updated = []

            for order in order_instances:
                order.route = route_master_instance
                orders_to_be_updated.append(order)

            logger.info('Data arranged for updation of route')
            with transaction.atomic():
                # Update orders
                if orders_to_be_updated:
                    OrderData.objects.bulk_update(orders_to_be_updated, ['route'])
                
                # Delete existing LineCCRDetails records
                LineCCRDetails.objects.filter(order__in=order_instances).delete()
                
                # Create new LineCCRDetails records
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

                
                if new_ccr_details_records:
                    LineCCRDetails.objects.bulk_create(new_ccr_details_records)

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