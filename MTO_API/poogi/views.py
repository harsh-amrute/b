import calendar
from collections import defaultdict
import decimal
from django.shortcuts import render
from rest_framework.views import APIView
from rest_framework import status
from mto_app.common.commonfunctions import CustomPagination, ExcelExportData, api_response, filter_closed_orders_data_by_params, get_weeks_in_month_till_date, get_OTIF_status_of_order, get_past_month_date,filter_order_data_by_params, getOTIFStatusValue , GetUserDetails, DataPermissionFilterForOrderData, get_range_index
from drf_yasg.utils import swagger_auto_schema
from drf_yasg import openapi
from django.db.models import Count, F, Subquery
from mto_app.models import BMReportRemarks, CCRUtilizationHistory, DBRSettings, OrderData,POOGIMajorReason,POOGIMinorReason,ClosedOrders, ProjectionOrder, ReportConfiguration, FailureReasonsTrend, ProjectionOrderDetails
from .models import *
import logging
from datetime import date, datetime, timedelta
from django.db.models import IntegerField, Case, When
from django.db import transaction
from mto_app.utils import OTIFTags, DBR_Settings, Report_Configurations, eReportName
from dateutil.relativedelta import relativedelta

# Create your views here.


logger = logging.getLogger(__name__)


class GetDelayedOrdersForPoogiReasonAssignmentView(APIView):
    pagination = CustomPagination
    @swagger_auto_schema(
        operation_description='Get delayed orders for POOGI reason assignment',
        manual_parameters=[
            openapi.Parameter('isAssigned', openapi.IN_QUERY, type=openapi.TYPE_INTEGER, description='get orders based on POOGI reason assigned or not', required=True),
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
        return self.getdelayedOrderForPoogiReasondata(request)

    def put(self, request):
        return self.getdelayedOrderForPoogiReasondata(request, method='PUT')

    def getdelayedOrderForPoogiReasondata(self, request, method='GET'):
        try:
            headers = None
            if method == 'PUT':
                data = request.data
                headers = data.get('headers', {}) if data else None
            else:
                data = None
            export = request.GET.get('export')
            export_param = bool(int(export)) if export else None
            report_name = request.GET.get('report_name')

            isAssigned = request.GET.get('isAssigned')
            if isAssigned is None:
                return api_response(msg='isAssigned parameter is required', status_code=status.HTTP_400_BAD_REQUEST)

            filter_condition = {'major_reason__isnull': True} if not bool(int(isAssigned)) else {}
            filter_history_condition = {'major_reason__isnull': True} if not bool(int(isAssigned)) else {}

            filter_data = request.data
            colors_of_orders = ['Black']
            product_permissions,location_permissions,is_admin = GetUserDetails(filter_data)
            logger.info('Permission data is fetched from the payload')

            order_data = OrderData.objects.filter(**filter_condition, color__in=colors_of_orders).values(
                'order_id', 'line_id', 'order_key', 'item', 'ccr__ccr_id', 'item__item_description',
                'item__item_code', 'plant', 'plant__plant_name', 'due_date', 'planned_release_date',
                'actual_released_date', 'bpp', 'total_qty', 'customer__cust_name', 'customer__cust_code',
                'major_reason', 'minor_reason', 'allocated_fg', 'vf_order_type', 'color', 'dept__dept_id',
                'order_attributes', 'line_order_attributes', 'computed_line_attributes'
            )
            logger.info('Fetched the data for the delayed orders')
            order_data = DataPermissionFilterForOrderData(order_data, product_permissions, location_permissions, is_admin)
            logger.info('Filtered the order data based on the permissions of the user')

            order_data = filter_order_data_by_params(order_data, filter_data)

            closed_order_data = ClosedOrders.objects.filter(**filter_history_condition, color__in=colors_of_orders).values(
                'order_id', 'line_id', 'order_key', 'item', 'ccr__ccr_id', 'item__item_description',
                'item__item_code', 'plant', 'plant__plant_name', 'due_date', 'planned_release_date',
                'actual_released_date', 'bpp', 'total_qty', 'customer__cust_name', 'customer__cust_code',
                'major_reason', 'minor_reason', 'allocated_fg', 'closure_date', 'vf_order_type', 'color', 'dept__dept_id',
                'order_attributes', 'line_order_attributes', 'computed_line_attributes'
            )
            logger.info('Fetched the order history data')
            closed_order_data = DataPermissionFilterForOrderData(closed_order_data, product_permissions, location_permissions, is_admin)
            logger.info('Filtered the closed order data based on the permissions of the user')

            closed_order_data = filter_order_data_by_params(closed_order_data, filter_data)

            # Combine order data
            result = [self.create_combined_data(data, order_status="Open") for data in order_data]
            result.extend([self.create_combined_data(data, order_status="Close") for data in closed_order_data])

            # Sort the result by BPP
            sorted_data = sorted(result, key=lambda x: x['bpp'], reverse=True)

            if export_param:
                if report_name and headers:
                    return ExcelExportData(sorted_data, report_name, eReportName.reasonForDelayedOrder.value, headers)
                else:
                    return api_response(msg='Report name or header is not provided', status_code=status.HTTP_400_BAD_REQUEST)

            paginator = CustomPagination()
            paginated_response_data = paginator.paginate_queryset(sorted_data, request)
            return paginator.get_paginated_response(paginated_response_data, msg='Data fetched successfully', status_code=status.HTTP_200_OK)

        except Exception as ex:
            logger.info(f'An exception occurred in the POOGI delayed orders view due to: {str(ex)}')
            return api_response(msg=f'An exception occurred in the POOGI delayed orders view due to: {str(ex)}', status_code=status.HTTP_400_BAD_REQUEST)

    def create_combined_data(self, data, order_status="Open"):
        combined_data = {
            'oid': data['order_id'],
            'lid': data['line_id'],
            'ok': data['order_key'],
            'cl': data['color'],
            'it': data['item'],
            'ic': data['item__item_code'],
            'ot': data['vf_order_type'],
            'pid': data['plant'],
            'pln': data['plant__plant_name'],
            'dd': data['due_date'],
            'prd': data['planned_release_date'],
            'bpp': data['bpp'] if data['bpp'] is not None else 0,
            'os': order_status,
            'afg': data['allocated_fg'] if data['allocated_fg'] else 'NA',
            'ed': (data['closure_date'] - data['actual_released_date']).days if order_status == "Close" and data.get('closure_date') else abs((date.today() - data['actual_released_date']).days) if data['actual_released_date'] else 0,
            'rdd': (data['actual_released_date'] - data['planned_release_date']).days if data['actual_released_date'] and data['planned_release_date'] else 0,
            'qdd': (data['closure_date'] - data['due_date']).days if order_status == "Close" and data.get('closure_date') else (date.today() - data['due_date']).days if data['due_date'] else 0,
            'tq': data['total_qty'],
            'cn': data['customer__cust_name'],
            'cc': data['customer__cust_code'],
            'maj': data['major_reason'],
            'min': data['minor_reason'],
            'r': []
        }
        line_attr = data['line_order_attributes']
        if line_attr:
            combined_data.update(line_attr)
        
        # Update combined_data with order_attributes
        order_attr = data['order_attributes']
        if order_attr:
            combined_data.update(order_attr)
        
        comp_line_attr = data['computed_line_attributes']
        if comp_line_attr:
            combined_data.update(comp_line_attr)

        return combined_data

#get Analytics data for the Delayed orders for poogi reason assignment
class GetPoogiReasonsForDelayedOrdersAnalyticsDataView(APIView):
    @swagger_auto_schema(
        operation_description='Get the analytics data for the delayed order for poogi reason assignment',
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )
    def get(self,request):
        try:
            order_counts = OrderData.objects.aggregate(
            total_count = Count('order_id'),
            unassigned=Count(Case(When(major_reason__isnull=True, then=1), output_field=IntegerField())),
            assigned=Count(Case(When(major_reason__isnull=False, then=1), output_field=IntegerField()))
            )
            logger.info('Data for unassigned poogi reasons from order data is fetched')

            closed_order_counts = ClosedOrders.objects.aggregate(
            total_count = Count('order_id'),
            unassigned=Count(Case(When(major_reason__isnull=True, then=1), output_field=IntegerField())),
            assigned=Count(Case(When(major_reason__isnull=False, then=1), output_field=IntegerField()))
            )
            logger.info('Data for unassigned poogi reasons from closed orders is fetched')
            result = {}
            if order_counts:
                result['open'] = order_counts
            if closed_order_counts:
                result['closed'] = closed_order_counts
            return api_response(data=result,msg='The data has been fetched successfully',status_code=status.HTTP_200_OK)
        except Exception as ex:
            logger.info(f'An Exception has occured in the get analytics view due to {str(ex)}')
            return api_response(msg=f'An Exception has occured in the get analytics view due to {str(ex)}',status_code=status.HTTP_400_BAD_REQUEST)


class AssignPoogiReasonForOrdersView(APIView):
    @swagger_auto_schema(
        operation_description='Assign the poogi reasons for the selected orders',
        request_body=openapi.Schema(
                type=openapi.TYPE_ARRAY,
                items=openapi.Schema(
                    type=openapi.TYPE_OBJECT,
                    properties={
                            'ok' : openapi.Schema(type=openapi.TYPE_STRING,description='order key'),
                            'majid' : openapi.Schema(type=openapi.TYPE_INTEGER,description='major reason id'),
                            'minid' : openapi.Schema(type=openapi.TYPE_INTEGER,description='minor reason id')
                    }
                )
        ),
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )
    def put(self,request):
        try:
            data = request.data.get('data')
            order_keys = [order['ok'] for order in data]
            major_reasons_ids = [order['majid'] for order in data]
            min_reasons_ids = [order['minid'] for order in data]
            order_data_instances = OrderData.objects.filter(order_key__in = order_keys)
            order_data_dictionary = {order.order_key : order for order in order_data_instances}
            logger.info('Fetched order data instances')

            closed_order_data_instances = ClosedOrders.objects.filter(order_key__in = order_keys)
            closed_order_dictionary = {order.order_key : order for order in closed_order_data_instances}
            logger.info('Fetched order history instances')

            major_reasons_instance_dictionary = {data.major_reason_id : data for data in POOGIMajorReason.objects.filter(major_reason_id__in = major_reasons_ids)}
            minor_reasons_instance_dictionary = {data.minor_reason_id : data for data in POOGIMinorReason.objects.filter(minor_reason_id__in = min_reasons_ids)}
            
            order_data_to_be_updated = []
            closed_order_to_be_updated = []

            for data in data:
                order_key = data['ok']
                order_instance = order_data_dictionary.get(order_key,{})
                closed_order_instance = closed_order_dictionary.get(order_key,{})
                if order_instance:
                    order_instance.major_reason = major_reasons_instance_dictionary.get(data['majid'])
                    order_instance.minor_reason = minor_reasons_instance_dictionary.get(data['minid'])
                    order_data_to_be_updated.append(order_instance)
                elif closed_order_instance:
                    closed_order_instance.major_reason = major_reasons_instance_dictionary.get(data['majid'])
                    closed_order_instance.minor_reason = minor_reasons_instance_dictionary.get(data['minid'])
                    closed_order_to_be_updated.append(closed_order_instance)
            
            fields_for_data = {
                'major_reason',
                'minor_reason'
            }
            
            with transaction.atomic():
                if order_data_to_be_updated:
                    OrderData.objects.bulk_update(order_data_to_be_updated,fields_for_data)
                if closed_order_to_be_updated:
                    ClosedOrders.objects.bulk_update(closed_order_to_be_updated,fields_for_data)

            return api_response(msg="Poogi Reason has been saved successfully",status_code=status.HTTP_200_OK)
        except Exception as ex:
            logger.info(f'An exception has occurred while saving the poogi reasons due to following exception {str(ex)}')
            return api_response(msg=f'An exception has occurred while saving the poogi reasons due to following exception {str(ex)}',status_code=status.HTTP_200_OK)



class GetBMReportRemarksView(APIView):
    @swagger_auto_schema(
        operation_description='Get the remarks for the order',
        manual_parameters=[
            openapi.Parameter('ok', openapi.IN_QUERY,type=openapi.TYPE_STRING,description='get remarks for particular orders',required=True),
        ],
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )
    def get(self,request):
        try:
            order_key = request.GET.get('ok')
            if not order_key:
                return api_response('Order key parameter is required',status_code=status.HTTP_400_BAD_REQUEST)
            order_remarks_data = BMReportRemarks.objects.filter(order = order_key).values('dept','remark','added_on','added_by').order_by('-added_on')
            logger.info('Fetched the remarks for the order')

            if not order_remarks_data:
                return api_response('No remarks are present for the order',status_code=status.HTTP_200_OK)
            else:
                return api_response(data = order_remarks_data,msg='Remarks have been fetched sucessfully',status_code=status.HTTP_200_OK)
        except Exception as ex:
            logger.error(f'An Eception has ocurred in the Get BM report remarks due to {str(ex)}')
            return api_response(msg=f'An Eception has ocurred in the Get BM report remarks due to {str(ex)}',status_code=status.HTTP_400_BAD_REQUEST)


class PoogiMajorMinorReasonMasterView(APIView):
    @swagger_auto_schema(
        operation_description='Get all the major minor reason for poogi',
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )
    def get(self,request):
        try:
            poogi_major_reasons = POOGIMajorReason.objects.prefetch_related('poogi_minor_reason_poogi_major_reason').values('major_reason_id','major_reason_code','major_reason_desc','plant',
            'poogi_minor_reason_poogi_major_reason__minor_reason_id', 'poogi_minor_reason_poogi_major_reason__minor_reason_code', 'poogi_minor_reason_poogi_major_reason__minor_reason_desc')
            logger.info('All the major and minor reasons fetched for the plants')

            response = {}
            for data in poogi_major_reasons:
                if data['plant'] not in response:
                    response[data['plant']] = {}
                if data['major_reason_id'] not in response[data['plant']]:
                    response[data['plant']][data['major_reason_id']] = {
                        'majid' : data['major_reason_id'],
                        'majd' : data['major_reason_desc'],
                        'min' : []
                    }
                response[data['plant']][data['major_reason_id']]['min'].append({
                    'minid' : data['poogi_minor_reason_poogi_major_reason__minor_reason_id'],
                    'minc' : data['poogi_minor_reason_poogi_major_reason__minor_reason_code'],
                    'mind' : data['poogi_minor_reason_poogi_major_reason__minor_reason_desc']
                })
            return api_response(data=response,msg="Poogi reason data has been fetched successfully",status_code=status.HTTP_200_OK)
        except Exception as ex:
            logger.info(f'An exception has ouccured in get poogi reasons api due to {str(ex)}')
            return api_response(msg=f'An exception has ouccured in get poogi reasons api due to {str(ex)}',status_code=status.HTTP_400_BAD_REQUEST)

        
class GetOTIFAnalysisView(APIView):
    @swagger_auto_schema(
        operation_description='Get OTIF (on time in full) screen data for orders',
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
    def get(self,request):
        return self.getOTIFAnalysisData(request)
    
    def put(self,request):
        return self.getOTIFAnalysisData(request,method = 'PUT')

    def getOTIFAnalysisData(self, request, method = 'GET'):
        try:
            if method == 'PUT':
                filter_data = request.data
            else:
                filter_data = None
            data_permission_data = request.data
            graphflag = request.GET.get('graphflag')
            graph_data_param = bool(int(graphflag)) if graphflag is not None else False
            export = request.GET.get('export')
            report_name = request.GET.get('report_name')
            export_param = bool(int(export)) if export is not None else False
            headers =  filter_data.get('headers',{}) if filter_data else None
            # Get the current date
            todays_date = datetime.now().date()

            # Get the first day of the current month
            first_day_of_current_month = todays_date.replace(day=1)
            orders = None
            order_ids = None
            from_date = ''
            to_date = ''
            # calculate from which month to which month data need to be collected
            if first_day_of_current_month == todays_date:
                from_month = todays_date - relativedelta(months=3)
                from_date = from_month.replace(day=1)
                to_date = todays_date + relativedelta(months=-1, day=31)
            elif todays_date > first_day_of_current_month:
                from_month = todays_date - relativedelta(months=2)
                from_date = from_month.replace(day=1)
                to_date = todays_date
            product_permissions,location_permissions,is_admin = GetUserDetails(data_permission_data)
            logger.info('Permission data is fetched from the payload')

            orders = ClosedOrders.objects.filter(closure_date__range=[from_date, to_date]).values('bpp', 'ccr', 'dept').annotate(plnt = F('plant__plant_name'),
                oid = F('order_id'), ot = F('vf_order_type'), lid = F('line_id'), ic = F('item__item_code'), id = F('item__item_description'), 
                oqty = F('total_qty'), dd = F('due_date'), cc = F('customer__cust_code'), cn = F('customer__cust_name'), 
                rdt = F('actual_released_date'), mjr_r = F('major_reason__major_reason_desc'), min_r = F('minor_reason__minor_reason_desc'),
                pqty = F('pending_qty'), order_entry_dt = F('order_entry_date'), cdt = F('closure_date'), oattr = F('order_attributes'), ov = F('order_value'), ott = F('ot_tag'), ift = F('if_tag'), cl = F('color'), oa = F('order_attributes'), cla = F('computed_line_attributes'), loa = F('line_order_attributes'))
            logger.info('orders data fetched successfully')

            orders = DataPermissionFilterForOrderData(orders, product_permissions, location_permissions, is_admin,True)
            logger.info('Filtered the closed order data based on the permissions of the user')

            if filter_data:
                orders = filter_closed_orders_data_by_params(orders,filter_data)
            
            order_ids = [order['oid'] for order in orders]
            line_item_ids = [order['lid'] for order in orders]

            # Step 1 and 2: Fetch projection order IDs associated with the given order ID and line ID directly
            projection_order_plant_codes = ProjectionOrderDetails.objects.filter(
                order_id__in=order_ids,
                line_item__in=line_item_ids
            ).values_list(
                'order_plant_code', flat=True
            )

            # Directly fetch the order_ids from ProjectionOrder using distinct order_plant_codes in a single query
            projection_order_ids = ProjectionOrder.objects.filter(
                order_plant_code__in=projection_order_plant_codes
            ).values_list('order_id', flat=True).distinct()

            # to get customer requested due date
            projection_orders = ProjectionOrder.objects.filter(order_id__in = projection_order_ids).values('order_id', 'customer_expected_date')
            logger.info('projection orders data fetched successfully')

            flags = [DBR_Settings.delivery_tolerance, DBR_Settings.mfg_tolerance, DBR_Settings.unit_of_measurement]
            dbr_settings = DBRSettings.objects.filter(flag__in = flags).values('flag', 'value')

            delivery_tolerance = 0
            mfg_tolerance = 0
            unit_of_measurement = ''

            for dbr_setting in dbr_settings:
                if dbr_setting['flag'] == DBR_Settings.delivery_tolerance:
                    delivery_tolerance = int(dbr_setting['value'])
                elif dbr_setting['flag'] == DBR_Settings.mfg_tolerance:
                    mfg_tolerance = int(dbr_setting['value'])
                elif dbr_setting['flag'] == DBR_Settings.unit_of_measurement:
                    unit_of_measurement = str(dbr_setting['value'])


            grid_orders = {}
            crdd = 0
            extend_of_delay = 0
            extend_of_delay_in_days = 0
            tag = 0
            if orders:
                for order in orders:
                    okey = (order['oid'],order['lid'])
                    if okey not in grid_orders:
                        grid_orders[okey] = []

                    # claculate extend of shortage value for orders
                    extend_of_shortage = ((order['pqty']/order['oqty']) * 100)

                    # fetch customer requested due date for orders
                    if projection_orders:
                        for p_order in projection_orders:
                            if order['oid'] == p_order['order_id']:
                                crdd = p_order['customer_expected_date']

                    # calculate extend of delay in days for orders
                    extend_of_delay = order['cdt'] - order['dd']
                    extend_of_delay_in_days = extend_of_delay.days

                    tag = get_OTIF_status_of_order(order['ott'], order['ift'])
                    
                    if tag == OTIFTags.OTIFNone:
                        continue

                    if export_param:
                        OTIF_tag_value = getOTIFStatusValue(tag)

                    grid_orders[okey].append({
                        'tag': OTIF_tag_value if export_param else tag,
                        'bpp': order['bpp'],
                        'plnt': order['plnt'],
                        'oid': order['oid'],
                        'ot': order['ot'],
                        'lid': order['lid'],
                        'ic': order['ic'],
                        'id': order['id'],
                        'oqty': order['oqty'],
                        'dd': order['dd'],
                        'cdt': order['cdt'],
                        'ed': extend_of_delay_in_days,
                        'es': extend_of_shortage,
                        'pqty': order['pqty'],
                        'cc': order['cc'],
                        'cn': order['cn'],
                        'crdd': crdd,
                        'rd': order['rdt'],
                        'mjr': order['mjr_r'],
                        'mnr': order['min_r'],
                        'cl' : order['cl']
                        })
                    
                    if order['loa']:
                        grid_orders[okey][0].update({**order['loa']})
                    
                    # Update combined_data with order_attributes   
                    if order['oa']:
                        grid_orders[okey][0].update(**order['oa'])
                    
                    if order['cla']:
                        grid_orders[okey][0].update(**order['cla'])

                    if order['oattr']:
                        grid_orders[okey][0].update({
                            **order['oattr']
                        })

            logger.info('extend of shortage value for orders fetched successfully')
            logger.info('extend of delay in days for orders fetched successfully')
            logger.info('grid orders fetched successfully')

            otif_list_data = []
            ot_n_if_list_data = []
            # Generate all days between start_date and end_date
            all_days = [from_date + timedelta(days=i) for i in range((to_date - from_date).days + 1)]
            # Filter for first days of each month
            first_day_of_all_month = [day for day in all_days if day.day == 1] # this is list of months, for which otif is calculated
            del first_day_of_all_month[-1]
            

            if graph_data_param and grid_orders:
                for first_date_of_month in first_day_of_all_month:
                    last_date_of_month = datetime(first_date_of_month.year, first_date_of_month.month, calendar.monthrange(first_date_of_month.year, first_date_of_month.month)[1])
                    
                    # OTIF value calculation
                    otif_sum = 0
                    otif_total_orders_in_month = 0
                    otif = 0

                    # OTIF plus value calculation
                    otif_plus_sum = 0
                    otif_plus_total_orders_in_month = 0
                    otif_plus = 0

                    # OT_N_IF value calculation (ot and if calculation)
                    ot_sum = 0
                    if_sum = 0
                    on_time = 0
                    in_full = 0

                    for key,orders in grid_orders.items():
                        for order in orders:
                            # calculate otif value for order between given months
                            if first_date_of_month.strftime('%Y-%m-%d') <= order['cdt'].strftime('%Y-%m-%d') <= last_date_of_month.strftime('%Y-%m-%d'):
                                pending_qty_as_per_mfg_tolerance = decimal.Decimal((mfg_tolerance/100)) * order['oqty']
                                otif_total_orders_in_month = otif_total_orders_in_month + 1
                                if order['ed'] <= 0 and order['pqty'] <= pending_qty_as_per_mfg_tolerance:
                                    otif_sum = otif_sum + 1
                                if order['ed'] <= 0:
                                    ot_sum = ot_sum + 1
                                if order['pqty'] <= pending_qty_as_per_mfg_tolerance:
                                    if_sum = if_sum + 1

                            # calculate otif plus value for order between given months with configurable value
                            if first_date_of_month.strftime('%Y-%m-%d') <= order['cdt'].strftime('%Y-%m-%d') <= last_date_of_month.strftime('%Y-%m-%d'):
                                pending_qty_as_per_mfg_tolerance = decimal.Decimal((mfg_tolerance/100)) * order['oqty']
                                otif_plus_total_orders_in_month = otif_plus_total_orders_in_month + 1
                                if (order['ed'] <= 0 or (order['ed'] > 0 and order['ed'] <= delivery_tolerance)) and order['pqty'] <= pending_qty_as_per_mfg_tolerance:
                                    otif_plus_sum = otif_plus_sum + 1

                        # calculation for otif
                        if otif_sum and otif_total_orders_in_month:
                            otif = (otif_sum/otif_total_orders_in_month) * 100
                            otif = round(otif, 2)

                        # calculation for ot
                        if ot_sum and otif_total_orders_in_month:
                            on_time = (ot_sum/otif_total_orders_in_month) * 100
                            on_time = round(on_time, 2)

                        # calculation for if
                        if if_sum and otif_total_orders_in_month:
                            in_full = (if_sum/otif_total_orders_in_month) * 100
                            in_full = round(in_full, 2)
                        
                        # calculation for otif plus
                        if otif_plus_sum and otif_plus_total_orders_in_month:
                            otif_plus = (otif_plus_sum/otif_plus_total_orders_in_month) * 100
                            otif_plus = round(otif_plus, 2)

                        formatted_month = f"{first_date_of_month:%B %Y}" # format => July 2024
                        month = formatted_month

                        otif_data = {
                            'otif_plus': otif_plus,
                            'otif': otif,
                            'm': month
                        }

                        ot_n_if_data = {
                            'ot': on_time,
                            'if': in_full,
                            'm': month
                        }

                    otif_list_data.append(otif_data)
                    ot_n_if_list_data.append(ot_n_if_data)
                logger.info('OTIF value calculated for given orders successfully')

                # distribute month in a week
                weeks_of_current_month = get_weeks_in_month_till_date(to_date)

                week_number = 0
                for i, week in enumerate(weeks_of_current_month):
                    week_number = week_number + 1
                    weeks_first_date, weeks_last_date = week

                    # OTIF value calculation
                    otif_sum = 0
                    otif_total_orders_in_month = 0
                    otif = 0

                    # OTIF plus value calculation
                    otif_plus_sum = 0
                    otif_plus_total_orders_in_month = 0
                    otif_plus = 0

                    # OT_N_IF value calculation (ot and if calculation)
                    ot_sum = 0
                    if_sum = 0
                    on_time = 0
                    in_full = 0

                    for key,orders in grid_orders.items():
                        for order in orders:
                            # calculate otif value for order between given weeks
                            if weeks_first_date.strftime('%Y-%m-%d') <= order['cdt'].strftime('%Y-%m-%d') <= weeks_last_date.strftime('%Y-%m-%d'):
                                pending_qty_as_per_mfg_tolerance = decimal.Decimal((mfg_tolerance/100)) * order['oqty']
                                otif_total_orders_in_month = otif_total_orders_in_month + 1
                                if order['ed'] <= 0 and order['pqty'] <= pending_qty_as_per_mfg_tolerance:
                                    otif_sum = otif_sum + 1
                                if order['ed'] <= 0:
                                    ot_sum = ot_sum + 1
                                if order['pqty'] <= pending_qty_as_per_mfg_tolerance:
                                    if_sum = if_sum + 1

                            # calculate otif plus value for order between given weeks with configurable value
                            if weeks_first_date.strftime('%Y-%m-%d') <= order['cdt'].strftime('%Y-%m-%d') <= weeks_last_date.strftime('%Y-%m-%d'):
                                pending_qty_as_per_mfg_tolerance = decimal.Decimal((mfg_tolerance/100)) * order['oqty']
                                otif_plus_total_orders_in_month = otif_plus_total_orders_in_month + 1
                                if (order['ed'] <= 0 or (order['ed'] > 0 and order['ed'] <= delivery_tolerance)) and order['pqty'] <= pending_qty_as_per_mfg_tolerance:
                                    otif_plus_sum = otif_plus_sum + 1

                        # calculation for otif
                        if otif_sum and otif_total_orders_in_month:
                            otif = (otif_sum/otif_total_orders_in_month) * 100
                            otif = round(otif, 2)

                        # calculation for ot
                        if ot_sum and otif_total_orders_in_month:
                            on_time = (ot_sum/otif_total_orders_in_month) * 100
                            on_time = round(on_time, 2)

                        # calculation for if
                        if if_sum and otif_total_orders_in_month:
                            in_full = (if_sum/otif_total_orders_in_month) * 100
                            in_full = round(in_full,2)

                        # calculation for otif plus
                        if otif_plus_sum and otif_plus_total_orders_in_month:
                            otif_plus = (otif_plus_sum/otif_plus_total_orders_in_month) * 100
                            otif_plus = round(otif_plus,2)

                        formatted_month = f"{weeks_first_date:%B %Y}"      # format => July 2024
                        formatted_month_week_value = formatted_month + ' - ' + 'wk ' + str(week_number)   # format => July 2024 - wk 1
                        month = formatted_month_week_value
                        
                        otif_data = {
                            'otif_plus': otif_plus,
                            'otif': otif,
                            'm': month
                        }

                        ot_n_if_data = {
                            'ot': on_time,
                            'if': in_full,
                            'm': month
                        }

                    otif_list_data.append(otif_data)
                    ot_n_if_list_data.append(ot_n_if_data)
                logger.info('OTIF plus value calculated for given orders successfully')
            
                # create otif graph data
                otif_graph = {
                    'start': from_date,
                    'end': to_date,
                    'data': otif_list_data
                }

                # create otif graph data
                ot_n_if_graph = {
                    'start': from_date,
                    'end': to_date,
                    'data': ot_n_if_list_data
                }

                graph = {
                    'otif': otif_graph,
                    'ot_n_if': ot_n_if_graph,
                    'uom': unit_of_measurement
                }
                # calculate graph data and send
                return api_response(data=graph, msg="Graph data fetched successfully", status_code=status.HTTP_200_OK)


            grid_orders_list = []
            for key, values in grid_orders.items():
                for value in values:
                    grid_orders_list.append(value)
            
            if export_param and (not graph_data_param):
                return ExcelExportData(grid_orders_list, report_name , eReportName.OTIFAnalysis.value, headers)
            logger.info('OTIF graph and grid data created successfully')

            # create paginated grid data
            paginator = CustomPagination()
            paginated_grid_response_data = paginator.paginate_queryset(grid_orders_list, request)
            logger.info("Returning the paginated response")
            return paginator.get_paginated_response(paginated_grid_response_data, msg="Data fetched successfully", status_code=status.HTTP_200_OK)
        except Exception as ex:
            logger.info(f'An Exception has occured in the get OTIF analysis view due to {str(ex)}')
            return api_response(msg=f'An Exception has occured in the get OTIF analysis view due to {str(ex)}',status_code=status.HTTP_400_BAD_REQUEST)


class OldGetOTandIFAnalysisView(APIView):
    @swagger_auto_schema(
        operation_description='Get OTandIF (on time and in full) screen data for orders',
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
    def get(self,request):
        return self.getOTandIFAnalysisData(request)
    
    def put(self,request):
        return self.getOTandIFAnalysisData(request,method = 'PUT')

    def getOTandIFAnalysisData(self, request, method = 'GET'):
        try:
            if method == 'PUT':
                filter_data = request.data
            else:
                filter_data = None
            graphflag = request.GET.get('graphflag')
            graph_data_param = bool(int(graphflag)) if graphflag is not None else False
            export = request.GET.get('export')
            report_name = request.GET.get('report_name')
            export_param = bool(int(export)) if export is not None else False
            headers =  filter_data.get('headers',{}) if filter_data else None
            data_permission_data = request.data
            # Get the current date
            todays_date = datetime.now().date()

            # Get the first day of the current month
            first_day_of_current_month = todays_date.replace(day=1)

            from_date = ''
            to_date = ''
            # calculate from which month to which month data need to be collected
            if first_day_of_current_month == todays_date:
                from_month = todays_date - relativedelta(months=3)
                from_date = from_month.replace(day=1)
                to_date = todays_date + relativedelta(months=-1, day=31)
            elif todays_date > first_day_of_current_month:
                from_month = todays_date - relativedelta(months=2)
                from_date = from_month.replace(day=1)
                to_date = todays_date
            product_permissions,location_permissions,is_admin = GetUserDetails(data_permission_data)
            logger.info('Permission data is fetched from the payload')
                
            orders = ClosedOrders.objects.filter(closure_date__range=[from_date, to_date]).values('bpp').annotate(plnt = F('plant__plant_name'),
                oid = F('order_id'), ot = F('vf_order_type'), lid = F('line_id'), ic = F('item__item_code'), id = F('item__item_description'), 
                oqty = F('total_qty'), dd = F('due_date'), cc = F('customer__cust_code'), cn = F('customer__cust_name'), 
                rdt = F('actual_released_date'), mjr_r = F('major_reason__major_reason_desc'), min_r = F('minor_reason__minor_reason_desc'),
                pqty = F('pending_qty'), order_entry_dt = F('order_entry_date'), cdt = F('closure_date'), oattr = F('order_attributes'))
            logger.info('orders data fetched successfully')

            orders = DataPermissionFilterForOrderData(orders,product_permissions,location_permissions,is_admin,True)
            logger.info('Filtered the closed order data based on the permissions of the user')

            if filter_data:
                orders = filter_closed_orders_data_by_params(orders,filter_data)

            order_ids = [order['oid'] for order in orders]

            # to get customer requested due date
            projection_orders = ProjectionOrder.objects.filter(order_id__in = order_ids).values('order_id', 'customer_expected_date')
            logger.info('projection orders data fetched successfully')

            grid_orders = {}
            crdd = 0
            extend_of_delay = 0
            extend_of_delay_in_days = 0
            tag = 0
            if orders:
                for order in orders:
                    okey = (order['oid'],order['lid'])
                    if okey not in grid_orders:
                        grid_orders[okey] = []

                    # claculate extend of shortage value for orders
                    extend_of_shortage = ((order['pqty']/order['oqty']) * 100)

                    # fetch customer requested due date for orders
                    if projection_orders:
                        for p_order in projection_orders:
                            if order['oid'] == p_order['order_id']:
                                crdd = p_order['customer_expected_date']

                    # calculate extend of delay in days for orders
                    extend_of_delay = order['cdt'] - order['dd']
                    extend_of_delay_in_days = extend_of_delay.days

                    tag = get_OTIF_status_of_order(order['pqty'], order['cdt'], order['dd'])

                    if export_param:
                        OTIF_tag_value = getOTIFStatusValue(tag)

                    grid_orders[okey].append({
                        'tag': OTIF_tag_value if export_param else tag,
                        'bpp': order['bpp'],
                        'plnt': order['plnt'],
                        'oid': order['oid'],
                        'ot': order['ot'],
                        'lid': order['lid'],
                        'ic': order['ic'],
                        'id': order['id'],
                        'oqty': order['oqty'],
                        'dd': order['dd'],
                        'cdt': order['cdt'],
                        'ed': extend_of_delay_in_days,
                        'es': extend_of_shortage,
                        'pqty': order['pqty'],
                        'cc': order['cc'],
                        'cn': order['cn'],
                        'crdd': crdd,
                        'rd': order['rdt'],
                        'mjr': order['mjr_r'],
                        'mnr': order['min_r']
                        })
                    if order['oattr']:
                        grid_orders[okey][0].update({
                            **order['oattr']
                        })

            logger.info('extend of shortage value for orders fetched successfully')
            logger.info('extend of delay in days for orders fetched successfully')
            logger.info('grid orders fetched successfully')

            ot_list_data = []
            if_list_data = []

            report_names = [Report_Configurations.OT_failed_difference_range, Report_Configurations.IF_failed_difference_range_in_percent]
            report_config_values = ReportConfiguration.objects.filter(report_name__in = report_names).values('report_name', 'json_value')
            OT_failed_difference_range = {}
            IF_failed_difference_range_in_percent = {}

            for report_config_value in report_config_values:
                if report_config_value['report_name'] == Report_Configurations.OT_failed_difference_range:
                    # Value is in numbers of attributes : "low", "high"
                    OT_failed_difference_range = report_config_value['json_value']
                elif report_config_value['report_name'] == Report_Configurations.IF_failed_difference_range_in_percent:
                    # Value is in percentage of attributes : "low", "high"
                    IF_failed_difference_range_in_percent = report_config_value['json_value']
                
            # Generate all days between start_date and end_date
            all_days = [from_date + timedelta(days=i) for i in range((to_date - from_date).days + 1)]
            # Filter for first days of each month
            first_day_of_all_month = [day for day in all_days if day.day == 1] # this is list of months, for which otif is calculated
            del first_day_of_all_month[-1]

            if graph_data_param:
                #calculate ot failed graph data
                for first_date_of_month in first_day_of_all_month:
                    last_date_of_month = datetime(first_date_of_month.year, first_date_of_month.month, calendar.monthrange(first_date_of_month.year, first_date_of_month.month)[1])

                    # OT in OTandIF Calculation
                    range1_ot_failed_order_count = 0
                    range2_ot_failed_order_count = 0
                    range3_ot_failed_order_count = 0
                    range4_ot_failed_order_count = 0

                    # OT in OTandIF Calculation
                    range1_1_2 = 0
                    range2_3_7 = 0
                    range3_8_15 = 0
                    range4_16_30 = 0

                    # IF in OTandIF Calculation
                    range1_if_failed_order_count = 0
                    range2_if_failed_order_count = 0
                    range3_if_failed_order_count = 0
                    range4_if_failed_order_count = 0
                    range5_if_failed_order_count = 0

                    # IF in OTandIF Calculation
                    range1_0_2 = 0
                    range2_20_40 = 0
                    range3_40_60 = 0
                    range4_60_80 = 0
                    range5_80_100 = 0

                    for key,orders in grid_orders.items():
                        for order in orders:
                            # calculate ot value for order between given months
                            if first_date_of_month.strftime('%Y-%m-%d') <= order['cdt'].strftime('%Y-%m-%d') <= last_date_of_month.strftime('%Y-%m-%d'):
                                order_on_time_failed_difference = order['cdt'] - order['dd']
                                ot_order_diff_in_days = order_on_time_failed_difference.days

                                if ot_order_diff_in_days > 0:
                                    for key, range_value in OT_failed_difference_range.items():
                                        start_of_range = range_value['low']
                                        end_of_range = range_value['high']
                                        if start_of_range <= ot_order_diff_in_days <= end_of_range:
                                            range1_ot_failed_order_count = range1_ot_failed_order_count + 1
                                        elif start_of_range <= ot_order_diff_in_days <= end_of_range:
                                            range2_ot_failed_order_count = range2_ot_failed_order_count + 1
                                        elif start_of_range <= ot_order_diff_in_days <= end_of_range:
                                            range3_ot_failed_order_count = range3_ot_failed_order_count + 1
                                        elif start_of_range <= ot_order_diff_in_days <= end_of_range:
                                            range4_ot_failed_order_count = range4_ot_failed_order_count + 1

                                if order['pqty'] > 0:
                                    order_in_full_failed_difference_in_percent = (order['pqty'] / order['oqty']) * 100
                                    for key, range_value in IF_failed_difference_range_in_percent.items():
                                        start_of_range = range_value['low']
                                        end_of_range = range_value['high']
                                        if start_of_range <= order_in_full_failed_difference_in_percent <= end_of_range:
                                            range1_if_failed_order_count = range1_if_failed_order_count + 1
                                        elif start_of_range <= order_in_full_failed_difference_in_percent <= end_of_range:
                                            range2_if_failed_order_count = range2_if_failed_order_count + 1
                                        elif start_of_range <= order_in_full_failed_difference_in_percent <= end_of_range:
                                            range3_if_failed_order_count = range3_if_failed_order_count + 1
                                        elif start_of_range <= order_in_full_failed_difference_in_percent <= end_of_range:
                                            range4_if_failed_order_count = range4_if_failed_order_count + 1
                                        elif start_of_range <= order_in_full_failed_difference_in_percent <= end_of_range:
                                            range5_if_failed_order_count = range5_if_failed_order_count + 1

                        # Calculation for OT Failed for multiple ranges

                        # calculation for ot range1
                        range1_1_2 = range1_ot_failed_order_count if range1_ot_failed_order_count else 0
                        
                        # calculation for ot range2
                        range2_3_7 = range2_ot_failed_order_count if range2_ot_failed_order_count else 0

                        # calculation for ot range3
                        range3_8_15 = range3_ot_failed_order_count if range3_ot_failed_order_count else 0

                        # calculation for ot range4
                        range4_16_30 = range4_ot_failed_order_count if range4_ot_failed_order_count else 0

                        # Calculation for IF Failed for multiple ranges

                        # calculation for if range1
                        range1_0_2 = range1_if_failed_order_count if range1_if_failed_order_count else 0
                        
                        # calculation for if range2
                        range2_20_40 = range2_if_failed_order_count if range2_if_failed_order_count else 0

                        # calculation for if range3
                        range3_40_60 = range3_if_failed_order_count if range3_if_failed_order_count else 0

                        # calculation for if range4
                        range4_60_80 = range4_if_failed_order_count if range4_if_failed_order_count else 0

                        # calculation for if range5
                        range5_80_100 = range5_if_failed_order_count if range5_if_failed_order_count else 0

                        formatted_month = f"{first_date_of_month:%B %Y}" # format => July 2024
                        month = formatted_month

                        ot_failed_data = {
                            "1_2_d": range1_1_2,
                            "3_7_d": range2_3_7,
                            "8_15_d": range3_8_15,
                            "16_30_d": range4_16_30,
                            'm': month
                        }

                        if_failed_data = {
                            "0_2_p": range1_0_2,
                            "20_40_p": range2_20_40,
                            "40_60_p": range3_40_60,
                            "60_80_p": range4_60_80,
                            "80_100_p": range5_80_100,
                            'm': month
                        }

                    ot_list_data.append(ot_failed_data)
                    if_list_data.append(if_failed_data)
                logger.info('OT failed and IF failed value calculated for given orders successfully')

                # distribute month in a week
                weeks_of_current_month = get_weeks_in_month_till_date(to_date)

                week_number = 0
                for i, week in enumerate(weeks_of_current_month):
                    week_number = week_number + 1
                    weeks_first_date, weeks_last_date = week

                    # OT in OTandIF Calculation
                    range1_ot_failed_order_count = 0
                    range2_ot_failed_order_count = 0
                    range3_ot_failed_order_count = 0
                    range4_ot_failed_order_count = 0

                    # OT in OTandIF Calculation
                    range1_1_2 = 0
                    range2_3_7 = 0
                    range3_8_15 = 0
                    range4_16_30 = 0

                    # IF in OTandIF Calculation
                    range1_if_failed_order_count = 0
                    range2_if_failed_order_count = 0
                    range3_if_failed_order_count = 0
                    range4_if_failed_order_count = 0
                    range5_if_failed_order_count = 0

                    # IF in OTandIF Calculation
                    range1_0_2 = 0
                    range2_20_40 = 0
                    range3_40_60 = 0
                    range4_60_80 = 0
                    range5_80_100 = 0

                    for key,orders in grid_orders.items():
                        for order in orders:
                            # calculate ot failed value for order between given weeks
                            if weeks_first_date.strftime('%Y-%m-%d') <= order['cdt'].strftime('%Y-%m-%d') <= weeks_last_date.strftime('%Y-%m-%d'):
                                order_on_time_difference = order['cdt'] - order['dd']
                                ot_order_diff_in_days = order_on_time_difference.days

                                if ot_order_diff_in_days > 0:
                                    for key, range_value in OT_failed_difference_range.items():
                                        start_of_range = range_value['low']
                                        end_of_range = range_value['high']
                                        if start_of_range <= ot_order_diff_in_days <= end_of_range:
                                            range1_ot_failed_order_count = range1_ot_failed_order_count + 1
                                        elif start_of_range <= ot_order_diff_in_days <= end_of_range:
                                            range2_ot_failed_order_count = range2_ot_failed_order_count + 1
                                        elif start_of_range <= ot_order_diff_in_days <= end_of_range:
                                            range3_ot_failed_order_count = range3_ot_failed_order_count + 1
                                        elif start_of_range <= ot_order_diff_in_days <= end_of_range:
                                            range4_ot_failed_order_count = range4_ot_failed_order_count + 1

                                if order['pqty'] > 0:
                                    order_in_full_failed_difference_in_percent = (order['pqty'] / order['oqty']) * 100
                                    for key, range_value in IF_failed_difference_range_in_percent.items():
                                        start_of_range = range_value['low']
                                        end_of_range = range_value['high']
                                        if start_of_range <= order_in_full_failed_difference_in_percent <= end_of_range:
                                            range1_if_failed_order_count = range1_if_failed_order_count + 1
                                        elif start_of_range <= order_in_full_failed_difference_in_percent <= end_of_range:
                                            range2_if_failed_order_count = range2_if_failed_order_count + 1
                                        elif start_of_range <= order_in_full_failed_difference_in_percent <= end_of_range:
                                            range3_if_failed_order_count = range3_if_failed_order_count + 1
                                        elif start_of_range <= order_in_full_failed_difference_in_percent <= end_of_range:
                                            range4_if_failed_order_count = range4_if_failed_order_count + 1
                                        elif start_of_range <= order_in_full_failed_difference_in_percent <= end_of_range:
                                            range5_if_failed_order_count = range5_if_failed_order_count + 1

                        # Calculation for OT Failed for multiple ranges

                        # calculation for ot range1
                        range1_1_2 = range1_ot_failed_order_count if range1_ot_failed_order_count else 0
                        
                        # calculation for ot range2
                        range2_3_7 = range2_ot_failed_order_count if range2_ot_failed_order_count else 0

                        # calculation for ot range3
                        range3_8_15 = range3_ot_failed_order_count if range3_ot_failed_order_count else 0

                        # calculation for ot range4
                        range4_16_30 = range4_ot_failed_order_count if range4_ot_failed_order_count else 0

                        # Calculation for IF Failed for multiple ranges

                        # calculation for if range1
                        range1_0_2 = range1_if_failed_order_count if range1_if_failed_order_count else 0
                        
                        # calculation for if range2
                        range2_20_40 = range2_if_failed_order_count if range2_if_failed_order_count else 0

                        # calculation for if range3
                        range3_40_60 = range3_if_failed_order_count if range3_if_failed_order_count else 0

                        # calculation for if range4
                        range4_60_80 = range4_if_failed_order_count if range4_if_failed_order_count else 0

                        # calculation for if range5
                        range5_80_100 = range5_if_failed_order_count if range5_if_failed_order_count else 0

                        formatted_month = f"{weeks_first_date:%B %Y}"      # format => July 2024
                        formatted_month_week = formatted_month + ' - ' + 'wk ' + str(week_number)   # format => July 2024 - wk 1
                        month = formatted_month_week
                        
                        ot_failed_data = {
                            "1_2_d": range1_1_2,
                            "3_7_d": range2_3_7,
                            "8_15_d": range3_8_15,
                            "16_30_d": range4_16_30,
                            'm': month
                        }

                        if_failed_data = {
                            "0_2_p": range1_0_2,
                            "20_40_p": range2_20_40,
                            "40_60_p": range3_40_60,
                            "60_80_p": range4_60_80,
                            "80_100_p": range5_80_100,
                            'm': month
                        }

                    ot_list_data.append(ot_failed_data)
                    if_list_data.append(if_failed_data)
                logger.info('OTIF plus value calculated for given orders successfully')
            
                # create ot failed graph data
                ot_failed_graph = {
                    'start': from_date,
                    'end': to_date,
                    'data': ot_list_data
                }

                # create if failed graph data
                if_failed_graph = {
                    'start': from_date,
                    'end': to_date,
                    'data': if_list_data
                }

                # create graph data
                graph = {
                    'ot': ot_failed_graph,
                    'if': if_failed_graph
                }
                # create graph data and send
                return api_response(data=graph, msg="Graph data fetched successfully", status_code=status.HTTP_200_OK)

            # create grid data
            grid_orders_list = []
            for key, values in grid_orders.items():
                for value in values:
                    grid_orders_list.append(value)
            
            if export_param and (not graph_data_param):
                return ExcelExportData(grid_orders_list, report_name ,eReportName.OTIFAnalysis.value, headers)
            logger.info('OTandIF graph and grid data created successfully')

            # create paginated grid data
            paginator = CustomPagination()
            paginated_grid_response_data = paginator.paginate_queryset(grid_orders_list, request)
            logger.info("Returning the paginated response")
            return paginator.get_paginated_response(paginated_grid_response_data, msg="Data fetched successfully", status_code=status.HTTP_200_OK)
        except Exception as ex:
            logger.info(f'An Exception has occured in the get OTIF analysis view due to {str(ex)}')
            return api_response(msg=f'An Exception has occured in the get OTIF analysis view due to {str(ex)}',status_code=status.HTTP_400_BAD_REQUEST)    

class GetOTandIFAnalysisView(APIView):
    @swagger_auto_schema(
        operation_description='Get OTandIF (on time and in full) screen data for orders',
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
    def get(self,request):
        return self.getOTandIFAnalysisData(request)
    
    def put(self,request):
        return self.getOTandIFAnalysisData(request,method = 'PUT')

    def getOTandIFAnalysisData(self, request, method = 'GET'):
        try:
            if method == 'PUT':
                filter_data = request.data
            else:
                filter_data = None
            graphflag = request.GET.get('graphflag')
            graph_data_param = bool(int(graphflag)) if graphflag is not None else False
            export = request.GET.get('export')
            report_name = request.GET.get('report_name')
            export_param = bool(int(export)) if export is not None else False
            headers =  filter_data.get('headers',{}) if filter_data else None
            data_permission_data = request.data
            # Get the current date
            todays_date = datetime.now().date()

            # Get the first day of the current month
            first_day_of_current_month = todays_date.replace(day=1)

            from_date = ''
            to_date = ''
            # calculate from which month to which month data need to be collected
            if first_day_of_current_month == todays_date:
                from_month = todays_date - relativedelta(months=3)
                from_date = from_month.replace(day=1)
                to_date = todays_date + relativedelta(months=-1, day=31)
            elif todays_date > first_day_of_current_month:
                from_month = todays_date - relativedelta(months=2)
                from_date = from_month.replace(day=1)
                to_date = todays_date
            product_permissions,location_permissions,is_admin = GetUserDetails(data_permission_data)
            logger.info('Permission data is fetched from the payload')

            orders = ClosedOrders.objects.filter(closure_date__range=[from_date, to_date]).values('bpp').annotate(plnt = F('plant__plant_name'),
                oid = F('order_id'), ot = F('vf_order_type'), lid = F('line_id'), ic = F('item__item_code'), id = F('item__item_description'), 
                oqty = F('total_qty'), dd = F('due_date'), cc = F('customer__cust_code'), cn = F('customer__cust_name'), 
                rdt = F('actual_released_date'), mjr_r = F('major_reason__major_reason_desc'), min_r = F('minor_reason__minor_reason_desc'),
                pqty = F('pending_qty'), order_entry_dt = F('order_entry_date'), cdt = F('closure_date'), oattr = F('order_attributes'), ott = F('ot_tag'), ift = F('if_tag'), cl = F('color'), oa = F('order_attributes'), cla = F('computed_line_attributes'), loa = F('line_order_attributes'))
            logger.info('Closed orders data fetched successfully')

            orders = DataPermissionFilterForOrderData(orders,product_permissions,location_permissions,is_admin,True)
            logger.info('Filtered the closed order data based on the permissions of the user')

            if filter_data:
                orders = filter_closed_orders_data_by_params(orders,filter_data)


            order_ids = [order['oid'] for order in orders]
            line_item_ids = [order['lid'] for order in orders]

            # Step 1 and 2: Fetch projection order IDs associated with the given order ID and line ID directly
            projection_order_plant_codes = ProjectionOrderDetails.objects.filter(
                order_id__in=order_ids,
                line_item__in=line_item_ids
            ).values_list(
                'order_plant_code', flat=True
            )

            # Directly fetch the order_ids from ProjectionOrder using distinct order_plant_codes in a single query
            projection_order_ids = ProjectionOrder.objects.filter(
                order_plant_code__in=projection_order_plant_codes
            ).values_list('order_id', flat=True).distinct()

            # to get customer requested due date
            projection_orders = ProjectionOrder.objects.filter(order_id__in = projection_order_ids).values('order_id', 'customer_expected_date')
            logger.info('projection orders data fetched successfully')

            grid_orders = {}
            crdd = 0
            extend_of_delay = 0
            extend_of_delay_in_days = 0
            tag = 0
            if orders:
                for order in orders:
                    okey = (order['oid'],order['lid'])
                    if okey not in grid_orders:
                        grid_orders[okey] = []

                    # claculate extend of shortage value for orders
                    extend_of_shortage = ((order['pqty']/order['oqty']) * 100)

                    # fetch customer requested due date for orders
                    if projection_orders:
                        for p_order in projection_orders:
                            if order['oid'] == p_order['order_id']:
                                crdd = p_order['customer_expected_date']

                    # calculate extend of delay in days for orders
                    extend_of_delay = order['cdt'] - order['dd']
                    extend_of_delay_in_days = extend_of_delay.days

                    tag = get_OTIF_status_of_order(order['ott'], order['ift'])
                    
                    if tag == 0:
                        continue

                    if export_param:
                        OTIF_tag_value = getOTIFStatusValue(tag)

                    grid_orders[okey].append({
                        'tag': OTIF_tag_value if export_param else tag,
                        'bpp': order['bpp'],
                        'plnt': order['plnt'],
                        'oid': order['oid'],
                        'ot': order['ot'],
                        'lid': order['lid'],
                        'ic': order['ic'],
                        'id': order['id'],
                        'oqty': order['oqty'],
                        'dd': order['dd'],
                        'cdt': order['cdt'],
                        'ed': extend_of_delay_in_days,
                        'es': extend_of_shortage,
                        'pqty': order['pqty'],
                        'cc': order['cc'],
                        'cn': order['cn'],
                        'crdd': crdd,
                        'rd': order['rdt'],
                        'mjr': order['mjr_r'],
                        'mnr': order['min_r'],
                        'cl' : order['cl']
                        })
                    if order['oa']:
                        grid_orders[okey][0].update({
                            **order['oa']
                        })
                    if order['cla']:
                        grid_orders[okey][0].update({
                            **order['cla']
                        })
                    if order['loa']:
                        grid_orders[okey][0].update({
                            **order['loa']
                        })
                    if order['oattr']:
                        grid_orders[okey][0].update({
                            **order['oattr']
                        })

            logger.info('extend of shortage value for orders fetched successfully')
            logger.info('extend of delay in days for orders fetched successfully')
            logger.info('grid orders fetched successfully')

            ot_list_data = []
            if_list_data = []

            report_names = [Report_Configurations.OT_failed_difference_range, Report_Configurations.IF_failed_difference_range_in_percent]
            report_config_values = ReportConfiguration.objects.filter(report_name__in = report_names).values('report_name', 'json_value')
            OT_failed_difference_range = {}
            IF_failed_difference_range_in_percent = {}

            for report_config_value in report_config_values:
                if report_config_value['report_name'] == Report_Configurations.OT_failed_difference_range:
                    # Value is in numbers of attributes : "low", "high"
                    OT_failed_difference_range = report_config_value['json_value']
                elif report_config_value['report_name'] == Report_Configurations.IF_failed_difference_range_in_percent:
                    # Value is in percentage of attributes : "low", "high"
                    IF_failed_difference_range_in_percent = report_config_value['json_value']
                
            # Generate all days between start_date and end_date
            all_days = [from_date + timedelta(days=i) for i in range((to_date - from_date).days + 1)]
            # Filter for first days of each month
            first_day_of_all_month = [day for day in all_days if day.day == 1] # this is list of months, for which otif is calculated
            del first_day_of_all_month[-1]

            if graph_data_param:
                ot_list_data = []
                if_list_data = []

                range_to_display_key_ot = {
                    'range1': '1_2_d',
                    'range2': '3_7_d',
                    'range3': '8_15_d',
                    'range4': '16_30_d'
                }
                range_to_display_key_if = {
                    'range1': '0_2_p',
                    'range2': '20_40_p',
                    'range3': '40_60_p',
                    'range4': '60_80_p',
                    'range5': '80_100_p'
                }

                # Monthly OTIF Failed Graph
                for first_date_of_month in first_day_of_all_month:
                    last_date_of_month = datetime(first_date_of_month.year, first_date_of_month.month, calendar.monthrange(first_date_of_month.year, first_date_of_month.month)[1])

                    ot_failed_counts = {k: 0 for k in OT_failed_difference_range}
                    if_failed_counts = {k: 0 for k in IF_failed_difference_range_in_percent}

                    for _, orders in grid_orders.items():
                        for order in orders:
                            if first_date_of_month.strftime('%Y-%m-%d') <= order['cdt'].strftime('%Y-%m-%d') <= last_date_of_month.strftime('%Y-%m-%d'):
                                ot_days_diff = (order['cdt'] - order['dd']).days
                                
                                if ot_days_diff > 0:
                                    key = get_range_index(ot_days_diff, OT_failed_difference_range)
                                    if key:
                                        ot_failed_counts[key] += 1
                                
                                if order['pqty'] > 0:
                                    if_percent_diff = (order['pqty'] / order['oqty']) * 100
                                    key = get_range_index(if_percent_diff, IF_failed_difference_range_in_percent)
                                    if key:
                                        if_failed_counts[key] += 1

                    month = f"{first_date_of_month:%B %Y}"

                    ot_entry = {value: ot_failed_counts.get(key, 0) for key, value in range_to_display_key_ot.items()}
                    ot_entry["m"] = month
                    ot_list_data.append(ot_entry)

                    if_entry = {value: if_failed_counts.get(key, 0) for key, value in range_to_display_key_if.items()}
                    if_entry["m"] = month
                    if_list_data.append(if_entry)

                logger.info('OT and IF failed data (monthly) calculated successfully')

                # Weekly OTIF Failed Graph
                weeks_of_current_month = get_weeks_in_month_till_date(to_date)

                for week_number, (week_start, week_end) in enumerate(weeks_of_current_month, start=1):
                    ot_failed_counts = {k: 0 for k in OT_failed_difference_range}
                    if_failed_counts = {k: 0 for k in IF_failed_difference_range_in_percent}

                    for _, orders in grid_orders.items():
                        for order in orders:
                            if week_start.strftime('%Y-%m-%d') <= order['cdt'].strftime('%Y-%m-%d') <= week_end.strftime('%Y-%m-%d'):
                                ot_days_diff = (order['cdt'] - order['dd']).days
                                if ot_days_diff > 0:
                                    key = get_range_index(ot_days_diff, OT_failed_difference_range)
                                    if key:
                                        ot_failed_counts[key] += 1

                                if order['pqty'] > 0:
                                    if_percent_diff = (order['pqty'] / order['oqty']) * 100
                                    key = get_range_index(if_percent_diff, IF_failed_difference_range_in_percent)
                                    if key:
                                        if_failed_counts[key] += 1

                    formatted_week = f"{week_start:%B %Y} - wk {week_number}"

                    ot_entry = {value: ot_failed_counts.get(key, 0) for key, value in range_to_display_key_ot.items()}
                    ot_entry["m"] = formatted_week
                    ot_list_data.append(ot_entry)

                    if_entry = {value: if_failed_counts.get(key, 0) for key, value in range_to_display_key_if.items()}
                    if_entry["m"] = formatted_week
                    if_list_data.append(if_entry)

                logger.info('OT and IF failed data (weekly) calculated successfully')

                graph = {
                    'ot': {
                        'start': from_date,
                        'end': to_date,
                        'data': ot_list_data
                    },
                    'if': {
                        'start': from_date,
                        'end': to_date,
                        'data': if_list_data
                    }
                }

                return api_response(data=graph, msg="Graph data fetched successfully", status_code=status.HTTP_200_OK)

            # If only grid export is requested
            grid_orders_list = [value for orders in grid_orders.values() for value in orders]

            if export_param and not graph_data_param:
                return ExcelExportData(grid_orders_list, report_name, eReportName.OTIFAnalysis.value, headers)

            # Paginate and return grid data
            paginator = CustomPagination()
            paginated_grid_response_data = paginator.paginate_queryset(grid_orders_list, request)
            logger.info("Returning the paginated response")
            return paginator.get_paginated_response(paginated_grid_response_data, msg="Data fetched successfully", status_code=status.HTTP_200_OK)

        except Exception as ex:
            logger.info(f'An Exception has occured in the get OTIF analysis view due to {str(ex)}')
            return api_response(msg=f'An Exception has occured in the get OTIF analysis view due to {str(ex)}',status_code=status.HTTP_400_BAD_REQUEST)    


class GetResourceUtilizationAndWIPProfileView(APIView):
    @swagger_auto_schema(
        operation_description="Get Utilization and WIP Data",
        manual_parameters=[
            openapi.Parameter('plantid', openapi.IN_QUERY, description="Plant ID", type=openapi.TYPE_INTEGER),
            openapi.Parameter('deptid', openapi.IN_QUERY, description="Department ID", type=openapi.TYPE_INTEGER),
            openapi.Parameter('ccrid', openapi.IN_QUERY, description="CCR ID", type=openapi.TYPE_INTEGER),
            openapi.Parameter('hs', openapi.IN_QUERY, description="Horizon Start date", type=openapi.TYPE_STRING),
            openapi.Parameter('he', openapi.IN_QUERY, description="Horizon End date", type=openapi.TYPE_STRING),
        ],
        responses={
            200: openapi.Response(description="Successful response"),
            400: "Bad Request: Error retrieving data"
        }
    )
    def get(self, request, format=None):
        try:
            plantid = request.GET.get('plantid')
            deptid = request.GET.get('deptid')
            ccrid = request.GET.get('ccrid')
            hs = request.GET.get('hs')
            he = request.GET.get('he')

            start_date = datetime.strptime(hs, "%Y-%m-%d").date()
            end_date = datetime.strptime(he, "%Y-%m-%d").date()

             # Initialize filter dictionary
            filter_kwargs = {
                'entry_on__range': [start_date, end_date],
                'ccr_id__is_valid': True
            }

            if plantid:
                filter_kwargs['ccr_id__plant'] = plantid
            if deptid:
                filter_kwargs['ccr_id__dept'] = deptid

            ccr_utilization_history = CCRUtilizationHistory.objects.filter(**filter_kwargs).values('ccr_id', 'entry_on', 'produced','capacity', 'ccr_id__ccr_name','wip_released_days','ccr_id__cumulative_wip_limit','cumulative_wip_limit')
            logger.info('Fetched records from CCR Utilization History table based on filters')

            # Calculate Utilization value
            ccrwise_percent_utilization = defaultdict(list)
            for record in ccr_utilization_history:
                produced = record['produced']
                capacity = record['capacity']
                percent_utilization = round((produced / capacity) * 100, 2) if capacity else 0
                record['percent_utilization'] = percent_utilization
                ccrwise_percent_utilization[record['ccr_id__ccr_name']].append(percent_utilization)

            # Calculate average percent_utilization for each ccr_id
            result = []
            for ccr_name, percent_list in ccrwise_percent_utilization.items():
                avg_wip_released = sum(percent_list) / len(percent_list) if percent_list else 0
                result.append({
                    'ccr': ccr_name,
                    'aup': round(avg_wip_released, 2)
                })
            logger.info('Fetched Utilization values')

            # Calculate WIP Limit
            ccrwise_wip_data = defaultdict(list)
            ccrwise_wip_limits = {}
            for record in ccr_utilization_history:
                ccr_wip_limit = record['ccr_id__cumulative_wip_limit']
                wip_released_days = record['wip_released_days']
                record['wip_released_days'] = wip_released_days
                ccrwise_wip_data[record['ccr_id__ccr_name']].append(wip_released_days)
                ccrwise_wip_limits[record['ccr_id__ccr_name']] = ccr_wip_limit

            wip_result = {
                'ulimit': [],
                'olimit': []
            }

            threshold_value = float(DBRSettings.objects.get(flag="WIPThresholdLimit").value)

            for ccr_name, wip_released_days_list in ccrwise_wip_data.items():
                avg_wip_released = sum(wip_released_days_list) / len(wip_released_days_list) if wip_released_days_list else 0
                ccr_wip_limit = ccrwise_wip_limits[ccr_name]
                threshold_limit = ccr_wip_limit * (1 + threshold_value / 100)
                
                if threshold_limit > avg_wip_released:
                    wip_result['ulimit'].append({
                        'ccr': ccr_name,
                        'awip': round(avg_wip_released, 2),
                        'lm': round(ccr_wip_limit, 2),
                        'us': round((avg_wip_released / ccr_wip_limit) * 100, 2) if ccr_wip_limit != 0 else 0
                    })
                else:
                    wip_result['olimit'].append({
                        'ccr': ccr_name,
                        'awip': round(avg_wip_released, 2),
                        'lm': round(ccr_wip_limit, 2),
                        'us': round((avg_wip_released / ccr_wip_limit) * 100, 2) if ccr_wip_limit != 0 else 0
                    })
            logger.info('Fetched WIP Limit values')

            # Analytics part
            analytics = {}
            ccr = {}

            max_awip_days = ''
            if wip_result['olimit']:
                max_awip_days = max(wip_result['olimit'], key=lambda x: x['us'])
            elif wip_result['ulimit']:
                max_awip_days = max(wip_result['ulimit'], key=lambda x: x['us'])

            if max_awip_days:
                ccr_name = max_awip_days['ccr']

            # Filter ccr_utilization_history for the specific ccr_name
            if ccrid: 
                filtered_data = [record for record in ccr_utilization_history if str(record['ccr_id']) == str(ccrid)]
            else:
                filtered_data = [record for record in ccr_utilization_history if record['ccr_id__ccr_name'] == ccr_name]

            if filtered_data:
                ccr["ccr_id"] = filtered_data[0]['ccr_id']
                ccr["ccr_name"] = filtered_data[0]['ccr_id__ccr_name']

            # Populate the analytics dictionary
            for record in filtered_data:
                date = record['entry_on'].strftime('%Y-%m-%d')  # Ensure date is formatted as string
                percent_utilization = record['percent_utilization']
                history_wip_limit = record['cumulative_wip_limit']
                wip_released_days = record['wip_released_days']
                
                threshold_limit = history_wip_limit * (1 + threshold_value / 100)
                wc_status = 'ol' if wip_released_days > threshold_limit else 'ul'

                analytics[date] = {
                    'up': percent_utilization,
                    'wc': wc_status
                }

            logger.info('Fetched Analytics data')

            response_data = {
                'utilization': result,
                'wiplimit': wip_result,
                'analytics': analytics,
                'ccr': ccr
            }

            return api_response(data = response_data, msg='Data fetched successfully', status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f'Error occurred: {e}')
            return api_response(error=f"Object does not exist: {str(e)}", status_code=status.HTTP_400_BAD_REQUEST)

class TopFailureReasonsView(APIView):
    
    @swagger_auto_schema(
        operation_description='Get top failure reasons for orders',
        manual_parameters=[
            openapi.Parameter('graphflag',openapi.IN_QUERY,description='Flag for fetching graph data',type=openapi.TYPE_INTEGER)
        ],
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )
    def get(self, request): 
        return self.topFailureReasons(request) 

    def put(self,request): 
        return self.topFailureReasons(request,method = 'PUT') 
         
    def get_major_minor_reasons_for_given_month(self, first_day, last_day, grid_orders, total_records_to_display):
        reasons = {}
        for order in grid_orders:
            if last_day <= order['cdt'] <= first_day:
                if order['mjr'] and order['mnr']:
                    reasonkey = str(order['mjr'] + " | " + order['mnr'])
                    if reasonkey in reasons:
                        reasons[reasonkey] += 1
                    else:
                        reasons[reasonkey] = 1
        
        if len(reasons) <= total_records_to_display:
            top_ten_reasons = reasons
        else :
            top_ten_reasons = dict(list(reasons.items())[:total_records_to_display])
        logger.info('major and minor reasosns based on OT and IF fetched successfully')
        return top_ten_reasons

    def topFailureReasons(self,request,method = 'GET'): 
        try:
            if method == 'PUT':
                filter_data = request.data
            else:
                filter_data = None

            graphflag = request.GET.get('graphflag')
            graph_data_param = bool(int(graphflag)) if graphflag is not None else False
            todays_date = datetime.now().date()
            data_permission_data = request.data
            total_records_to_display = int(DBRSettings.objects.get(flag="TopFailureReasons").value)
            product_permissions,location_permissions,is_admin = GetUserDetails(data_permission_data)
            logger.info('Permission data is fetched from the payload')

            orders = ClosedOrders.objects.exclude(major_reason_id__isnull=True, minor_reason_id__isnull=True).values('bpp', 'ccr', 'dept').annotate(plnt = F('plant__plant_name'),oid = F('order_id'), 
                ot = F('order_type__desc'), lid = F('line_id'), ic = F('item__item_code'), id = F('item__item_description'), 
                oqty = F('total_qty'), dd = F('due_date'), cc = F('customer__cust_code'), cn = F('customer__cust_name'), 
                rdt = F('actual_released_date'), mjr_r = F('major_reason__major_reason_desc'), 
                min_r = F('minor_reason__minor_reason_desc'), pqty = F('pending_qty'), cdt = F('closure_date'), ov = F('order_value'), ott = F('ot_tag'), ift = F('if_tag'), oa = F('order_attributes'), cla = F('computed_line_attributes'), loa = F('line_order_attributes'))
            logger.info('orders data fetched successfully')
            orders = DataPermissionFilterForOrderData(orders, product_permissions, location_permissions, is_admin,True)
            logger.info('Filtered the closed order data based on the permissions of the user')

            if filter_data:
                orders = filter_closed_orders_data_by_params(orders, filter_data)
            
            grid_orders = []
            tag = 0
            if orders:
                for order in orders:
                    tag = get_OTIF_status_of_order(order['ott'], order['ift'])
                    if tag == OTIFTags.OT_False_IF_False:
                        grid_orders.append({
                            'tag': tag,
                            'bpp': order['bpp'],
                            'plnt': order['plnt'],
                            'oid': order['oid'],
                            'ot': order['ot'],
                            'lid': order['lid'],
                            'ic': order['ic'],
                            'id': order['id'],
                            'oqty': order['oqty'],
                            'dd': order['dd'],
                            'cdt': order['cdt'],
                            'pqty': order['pqty'],
                            'cc': order['cc'],
                            'cn': order['cn'],
                            'mjr': order['mjr_r'],
                            'mnr': order['min_r']
                            })
                        if order['oa']:
                            grid_orders[0].update(**order['oa'])
                        if order['cla']:
                            grid_orders[0].update(**order['cla'])
                        if order['loa']:
                            grid_orders[0].update(**order['loa'])
            logger.info('grid orders fetched successfully')

            if graph_data_param:
                # for first past month
                last_range_day_of_first_month = get_past_month_date(todays_date)
                reasons_for_first_past_month = self.get_major_minor_reasons_for_given_month(todays_date, last_range_day_of_first_month, grid_orders, total_records_to_display)

                # for second past month
                last_range_day_of_second_month = get_past_month_date(last_range_day_of_first_month)
                first_range_day_of_first_month = last_range_day_of_first_month + timedelta(days=1)
                reasons_for_second_past_month = self.get_major_minor_reasons_for_given_month(first_range_day_of_first_month, last_range_day_of_second_month, grid_orders, total_records_to_display)
                
                OTIF_reasons = {
                    'm1': reasons_for_first_past_month,
                    'm2': reasons_for_second_past_month
                }
                logger.info('Top 10 reasons fetched successfully')
                return api_response(data = OTIF_reasons,msg='Data fetched successfully',status_code=status.HTTP_200_OK)

            paginator = CustomPagination()
            paginated_grid_response_data = paginator.paginate_queryset(grid_orders, request)
            logger.info("Returning the paginated response")
            return paginator.get_paginated_response(paginated_grid_response_data, msg="Data fetched successfully", status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.info(f'An Exception has occurred in the top failure reasons of {str(e)}')
            return api_response(msg=f'An Exception has occurred in the top failure reasons because of {str(e)}',status_code=status.HTTP_400_BAD_REQUEST)

class TrendOfFailureReasonsView(APIView):
    @swagger_auto_schema(
        operation_description='Get trend of failure reasons',
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )

    def get(self, request): 
        return self.trendOfFailureReasons(request) 

    def put(self,request): 
        return self.trendOfFailureReasons(request,method = 'PUT') 

    def get_impacted_OTIF_orders_with_reasons(self, first_day, last_day, orders):
        reasons = {}
        for order in orders:
            if first_day <= order['cdt'] <= last_day:
                reason_key = (order['mjr'], order['mnr'])
                reason = order['mjr'] + " - " + order['mnr']
                cdate = datetime.strptime(order['cdt'].strftime('%Y-%m-%d'), '%Y-%m-%d').strftime('%b %Y')
                if reason_key not in reasons:
                    reasons[reason_key] = {
                        'oc' : 0,
                        'mr' : {}
                    }
                if reason_key in reasons:
                    reasons[reason_key]['oc']+=1
                    if cdate not in reasons[reason_key]['mr']:
                        reasons[reason_key]['mr'][cdate] = {}
                    if (reason,order['clr']) not in reasons[reason_key]['mr'][cdate]:
                        reasons[reason_key]['mr'][cdate][(reason,order['clr'])] = {
                            'oc' : 0
                        }
                    reasons[reason_key]['mr'][cdate][(reason,order['clr'])] = {
                        'r': reason,
                        'cdt': cdate,
                        'oc': reasons[reason_key]['mr'][cdate][(reason,order['clr'])].get('oc',0) + 1,
                        'clr': order['clr']
                    }
        return reasons

    def get_monthwise_reasons(self, reasons):
        monthwise_reasons = {}
        for reason_key, reason_value in reasons.items():
            for cdt_key, cdt_value in reason_value['mr'].items():
                monthwise_reason_list = list(cdt_value.values())
                monthwise_reasons[cdt_key] = monthwise_reason_list
        return monthwise_reasons

    def trendOfFailureReasons(self,request,method = 'GET'): 
        try:
            if method == 'PUT':
                filter_data = request.data
            else:
                filter_data = None
            
            data_permission_data = request.data
            todays_date = datetime.now().date()
            first_day_of_current_month = todays_date.replace(day=1)
            first_day_of_initial_past_month = first_day_of_current_month - relativedelta(months=4)
            
            last_day_of_past_month = first_day_of_current_month - relativedelta(days=1)
            product_permissions,location_permissions,is_admin = GetUserDetails(data_permission_data)
            logger.info('Data permissions fetched successfully')

            orders = ClosedOrders.objects.filter(closure_date__range = [first_day_of_initial_past_month, todays_date]).exclude(major_reason_id__isnull=True, minor_reason_id__isnull=True).values('bpp', 'ccr', 'dept').annotate(plnt = F('plant__plant_name'),oid = F('order_id'), 
                lid = F('line_id'), pqty = F('pending_qty'), cdt = F('closure_date'), clr = F('color'), 
                id = F('item__item_description'), cc = F('customer__cust_code'), cn = F('customer__cust_name'), 
                mjr = F('major_reason__major_reason_desc'), mnr = F('minor_reason__minor_reason_desc'), 
                dd = F('due_date'), ov = F('order_value'), ot = F('order_type__desc'), ic = F('item__item_code'), ott = F('ot_tag'), ift = F('if_tag'))
            logger.info('orders data fetched successfully')
            orders = DataPermissionFilterForOrderData(orders, product_permissions,location_permissions,is_admin,True)
            logger.info('Filtered the closed order data based on the permissions of the user')
            
            if filter_data:
                orders = filter_closed_orders_data_by_params(orders, filter_data)

            flags = [DBR_Settings.unresolved_reason_threshold, DBR_Settings.emergent_reason_threshold]
            dbr_settings = DBRSettings.objects.filter(flag__in = flags).values('flag', 'value')

            unresolved_reason_threshold = 0
            emergent_reason_threshold = 0

            for dbr_setting in dbr_settings:
                if dbr_setting['flag'] == DBR_Settings.unresolved_reason_threshold:
                    unresolved_reason_threshold = int(dbr_setting['value'])
                elif dbr_setting['flag'] == DBR_Settings.emergent_reason_threshold:
                    emergent_reason_threshold = int(dbr_setting['value'])

            grid_orders = []
            tag = 0
            top_ten_unresolved_reasons = {}
            if orders:
                for order in orders:
                    tag = get_OTIF_status_of_order(order['ott'], order['ift'])
                    if tag == OTIFTags.OT_False_IF_False:
                        grid_orders.append({
                            'tag': tag,
                            'oid': order['oid'],
                            'lid': order['lid'],
                            'mjr': order['mjr'],
                            'mnr': order['mnr'],
                            'cdt': order['cdt'],
                            'clr': order['clr']
                            })
            logger.info('grid orders fetched successfully')
            
            past_four_month_OTIF_reasons = self.get_impacted_OTIF_orders_with_reasons(first_day_of_initial_past_month, last_day_of_past_month, grid_orders)
            logger.info('past four months OTIF orders fetched successfully')
            orders_with_unresolved_reasons = dict(sorted(past_four_month_OTIF_reasons.items(), key=lambda item: item[1]['oc'], reverse=True))
            if len(orders_with_unresolved_reasons) <= unresolved_reason_threshold:
                top_ten_unresolved_reasons = orders_with_unresolved_reasons
            else :
                top_ten_unresolved_reasons = dict(list(orders_with_unresolved_reasons.items())[:unresolved_reason_threshold])
            logger.info('top ten unresolved reasons fetched successfully')
            
            current_month_OTIF_reasons = self.get_impacted_OTIF_orders_with_reasons(first_day_of_current_month, todays_date, grid_orders)
            logger.info('current month OTIF reasons fetched successfully')

            emergent_reason_threshold_value = (emergent_reason_threshold/100)
            number_of_days_in_past_four_months = (last_day_of_past_month - first_day_of_initial_past_month).days + 1
            no_days_in_current_month = (todays_date - first_day_of_current_month).days + 1
            past_month_oc = 0
            current_month_oc = 0
            # if current_month_reasons and past_four_month_reasons:
            for key in past_four_month_OTIF_reasons:
                past_month_oc = past_four_month_OTIF_reasons[key]['oc']
                if key in current_month_OTIF_reasons:
                    current_month_oc = current_month_OTIF_reasons[key]['oc']
                # Calculate 15% increase of 'oc' value in past_four_month_reasons
                average_oc_of_past_four_months = past_month_oc / (number_of_days_in_past_four_months if number_of_days_in_past_four_months else 1)
                average_oc_of_current_month = current_month_oc / (no_days_in_current_month if no_days_in_current_month else 1)
                expected_increased_oc =average_oc_of_past_four_months + (average_oc_of_past_four_months * emergent_reason_threshold_value)
                # Check if the increased 'oc' value matches the 'oc' value in current_month_reasons
                if key in current_month_OTIF_reasons:
                    if round(expected_increased_oc,2) < round(average_oc_of_current_month,2):
                        # Insert new key 'e' with value 'true' in both dictionaries
                        past_four_month_OTIF_reasons[key]['e'] = True
                        current_month_OTIF_reasons[key]['e'] = True
                    elif round(expected_increased_oc,2) > round(average_oc_of_current_month,2):
                        # Insert new key 'dt' with value 'true' in both dictionaries
                        past_four_month_OTIF_reasons[key]['dt'] = True
                        if current_month_OTIF_reasons:
                            current_month_OTIF_reasons[key]['dt'] = True
                    if key in top_ten_unresolved_reasons:
                        # Insert new key 'ur' with value 'true' in both dictionaries
                        past_four_month_OTIF_reasons[key]['ur'] = True
                        if key in current_month_OTIF_reasons:
                            current_month_OTIF_reasons[key]['ur'] = True
            logger.info('emergent unresolved, downtrend reasons marked successfully')
            
            emergent_and_unresolved_issues = {key: value for key, value in past_four_month_OTIF_reasons.items() if value.get('e') and value.get('ur')}
            downward_trend = {key: value for key, value in past_four_month_OTIF_reasons.items() if value.get('dt')}

            if emergent_and_unresolved_issues:
                for key in emergent_and_unresolved_issues:
                    if 'e' in emergent_and_unresolved_issues[key]:
                        del emergent_and_unresolved_issues[key]['e']
                    if 'ur' in emergent_and_unresolved_issues[key]:
                        del emergent_and_unresolved_issues[key]['ur']

            if downward_trend:
                for key in downward_trend:
                    if 'dt' in downward_trend[key]:
                        del downward_trend[key]['dt']

            emergent_and_unresolved_reasons = self.get_monthwise_reasons(emergent_and_unresolved_issues)
            down_trend_reasons = self.get_monthwise_reasons(downward_trend)
            logger.info('monthwise reasons arranged successfully')
            response_data = {
                'eu': emergent_and_unresolved_reasons,
                'dt': down_trend_reasons
            }

            return api_response(data=response_data,msg="Trend of failure reasons data has been fetched successfully",status_code=status.HTTP_200_OK)
        except Exception as ex:
            logger.info(f'An exception has ouccured in get Trend of failure reasons api due to {str(ex)}')
            return api_response(msg=f'An exception has ouccured in Trend of failure reasons api due to {str(ex)}',status_code=status.HTTP_400_BAD_REQUEST)