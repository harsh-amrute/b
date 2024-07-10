import datetime
from functools import reduce
from operator import and_
from production.serializers import UpdateOrderDueDateSerializer
from mto_app.models import CCRMaster, FOL_Data, CCRItemTypeMapping, BufferItemTypeMapping, OrderData, OrderBufferMapping ,DDQChangesLog, OrderHistory
import logging
from drf_yasg.utils import swagger_auto_schema
from rest_framework.views import APIView
from rest_framework import status
from drf_yasg import openapi
from mto_app.common.commonfunctions import api_response, CustomPagination, color_mapping
from django.db.models import Q, F,Count
from datetime import date,timedelta
from django.db import transaction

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
                    order_log_instance = DDQChangesLog(order=order,org_due_date=order.due_date,is_unscheduled=True,is_due_date_changed=False,user_name=user_name, updated_on = datetime.datetime.utcnow(),reason = order_reason_dict.get(key))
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
                    order.computed_DD = None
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
                                        'computed_DD',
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
                    order_log_instance = DDQChangesLog(order=order,org_due_date=order.due_date,is_unscheduled=False,is_due_date_changed=True,user_name=user_name, updated_on = datetime.datetime.utcnow(), reason = requestData['r'])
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
            scheduledOrders =  OrderData.objects.filter(due_date__isnull = False).prefetch_related('route').annotate(oid=F('order_id'), lid=F('line_id') ,dd=F('due_date'), rnm=F('route__route_name'), odk=F('order_key')).values('oid','lid','odk','dd','rnm')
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
            for itemType in item_types_buffer:
                if itemType['item_type'] not in buffer_item_type_map:
                   buffer_item_type_map[itemType['item_type']] = {'id' : itemType['item_type'],
                                                                  'proc_size' : 0, 
                                                                  'prod_size' : 0, 
                                                                 }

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