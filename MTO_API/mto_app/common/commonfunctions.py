import calendar
from datetime import date, datetime, timedelta, timezone
import decimal
from enum import Enum
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework import status
import math
from mto_app.models import *
import logging
import re
import numpy as np
from django.db.models import Q, JSONField
from dateutil.relativedelta import relativedelta
from django.core.exceptions import FieldError
import pandas as pd
from io import BytesIO
from django.http import FileResponse
from mto_app.utils import OTIFTags,PermissionLevel
from xlsxwriter.utility import xl_rowcol_to_cell


from mto_app.utils import DBR_Settings, OTIFTags, eColors, ePageName, eVFOrderType

logger = logging.getLogger(__name__)

conditional_operators = {
        'lt': 'lt',
        'lte': 'lte',
        'gt': 'gt',
        'gte': 'gte',
        'sw': 'istartswith',
        'ew': 'iendswith',
        'et': 'exact',
        'cn': 'icontains',
        'dnc': 'donotcontains',
        'dsw': 'doesnotstartswith',
        'dew' : 'doesnotendswith',
        'hv' : 'hv',
        'net' : 'notequalto'
    }

class CustomPagination(PageNumberPagination):
    page_size = 15
    page_size_query_param = 'page_size'
    max_page_size = 100000

    def get_paginated_response(self, data, msg, status_code):
        total_pages = math.ceil(self.page.paginator.count / self.page.paginator.per_page)

        return api_response(
            data={
                'links': {
                    'next': self.get_next_link(),
                    'previous': self.get_previous_link()
                },
                'count': self.page.paginator.count,
                'nop': total_pages,  # 'nop' refers to number of pages
                'results': data
            },
            msg=msg,
            status_code=status_code
        )


def api_response(data=None, msg=None, error=None, status_code=status.HTTP_200_OK):
    response_content = {}
    if error:
        response_content = {"msg": error, "data": data}
    else:
        response_content = {"msg": msg, "data": data if data is not None else []}
    
    return Response(response_content, status=status_code)


#common function to fetch leaf nodes from BOMDetail
def fetch_leaf_nodes(order_item_code = None):
    if order_item_code:
        parent_item_codes = BOMHeader.objects.filter(parent_item_code__in = order_item_code).values_list('parent_item_code', flat=True)
    else:
        parent_item_codes = BOMHeader.objects.values_list('parent_item_code', flat=True)
    filtered_bom_details = BOMDetail.objects.exclude(component_item_code__in=parent_item_codes)
    filtered_bom_details_list = list(filtered_bom_details.values())
    component_item_codes = {detail['component_item_code'] for detail in filtered_bom_details_list}
    logger.info("Fetched leaf nodes from BOMDetail")
    return component_item_codes

# Sort the data based on "rmc": item_code in alphabetical order
def sort_key(s):                 
    return [int(text) if text.isdigit() else text.lower() for text in re.split('(\d+)', s)] 

# Color mapping for API's to avoid bigger json structure and get color initials
def color_mapping():
    color_map = {'Black':'B',"Blue":'Bl','Yellow':'Y','Red':'R','Green':'G','White':'W'}
    return color_map


def apply_filter_condition(queryset, field_name, filter_data, conditional_operators):
    op = filter_data.get('op')
    val = filter_data.get('val')
    lookup = conditional_operators.get(op)  
    if lookup and val:
        try:
            if op == 'net':  
                queryset = queryset.exclude(**{f'{field_name}__exact': val})
            elif op == 'dnc':  
                queryset = queryset.exclude(**{f'{field_name}__icontains': val})
            elif op == 'dsw': 
                queryset = queryset.exclude(**{f'{field_name}__istartswith': val})
            elif op == 'dnew':  
                queryset = queryset.exclude(**{f'{field_name}__iendswith': val})
            elif op == 'hv':  
                queryset = queryset.filter(**{f'{field_name}__isnull': False})
            elif op == 'et':
                if isinstance(val, (Decimal, int)):
                    queryset = queryset.filter(**{f'{field_name}__exact': val})
                elif isinstance(val, str):
                    queryset = queryset.filter(**{f'{field_name}__iexact': val.lower()})
            else:
                queryset = queryset.filter(**{f'{field_name}__{lookup}': val})
        except FieldError:
            pass
    return queryset


def filter_data_by_params(queryset, filters, conditional_operators = conditional_operators):
    for field_name, filter_data in filters.items():
        if isinstance(filter_data, list) and filter_data:
            queryset = queryset.filter(**{f'{field_name}__in': filter_data})
        elif isinstance(filter_data, dict) and filter_data:  # Apply conditional operators
            queryset = apply_filter_condition(queryset, field_name, filter_data, conditional_operators)
    return queryset 




# def filter_data_by_params(queryset, filters, conditional_operators=conditional_operators):
#     q_filters = Q()

#     for field_name, filter_data in filters.items():
#         try:
#             if isinstance(filter_data, list) and filter_data:
#                 q_filters &= Q(**{f'{field_name}__in': filter_data})
#             elif isinstance(filter_data, dict) and filter_data:
#                 op = filter_data.get('op')
#                 val = filter_data.get('val')
#                 lookup = conditional_operators.get(op)

#                 if lookup and val is not None:
#                     q_filters &= Q(**{f'{field_name}__{lookup}': val})
#                 elif op == 'net':
#                     q_filters &= ~Q(**{f'{field_name}__exact': val})
#                 elif op == 'dnc':
#                     q_filters &= ~Q(**{f'{field_name}__icontains': val})
#                 elif op == 'dsw':
#                     q_filters &= ~Q(**{f'{field_name}__istartswith': val})
#                 elif op == 'dnew':
#                     q_filters &= ~Q(**{f'{field_name}__iendswith': val})
#                 elif op == 'hv':
#                     q_filters &= Q(**{f'{field_name}__isnull': False})
#                 elif op == 'et':
#                     q_filters &= Q(**{f'{field_name}__iexact': val.lower()})
#         except FieldError:
#             pass
#     return queryset.filter(q_filters)

def filter_order_data_by_params(queryset, filters):
    if filters:
        prod_buff_query = filters.get('pbsz',{})
        proc_buff_query = filters.get('pcbsz',{})
        orders_based_on_buffers = set()
        order_buffer_data = OrderBufferMapping.objects.values('order__order_id','buffer','buffer__buffer_size','buffer__buffer_type__buffer_type')
        
        if prod_buff_query:
            prod_buff_op = conditional_operators.get(prod_buff_query.get('op',None),None)
            prod_val = prod_buff_query.get('val',None)
            if prod_buff_op:
                orders_based_on_buffers.update(
                    data['order__order_id'] 
                    for data in order_buffer_data.filter(**{f'buffer__buffer_size__{prod_buff_op}': prod_val}))
                
        if proc_buff_query:
            proc_buff_op = conditional_operators.get(proc_buff_query.get('op',None),None)
            proc_val = proc_buff_query.get('val',None)
            if proc_buff_op:
                orders_based_on_buffers.update(
                    data['order__order_id'] 
                    for data in order_buffer_data.filter(**{f'buffer__buffer_size__{proc_buff_op}': proc_val}))
                
        order_ids = filters.get('id',[])
        if orders_based_on_buffers:
            order_ids.extend(orders_based_on_buffers)
           
        order_filters = {
            'order_id': order_ids,  # List-based filter
            'line_id': filters.get('lid', []),  # List-based filter
            'ccr__ccr_id': filters.get('ccrid', []),  # List-based filter
            'customer__cust_code': filters.get('cc', []),  # List-based filter
            'customer__cust_name': filters.get('cn', []),  # List-based filter
            'plant__plant_name': filters.get('pn', []),  # List-based filter
            'item__item_description': filters.get('ide', {}),  # Text comparator filter  item__item_description
            'dept__dept_id' : filters.get('deptid',[]),
            'order_value' : filters.get('ov',{}),
            'vf_order_type' : filters.get('ms',[]),
            'item__item_code' : filters.get('ic',[])
        }
    if filters:
        return filter_data_by_params(queryset, order_filters)
    else:
        return queryset

def filter_overall_bm_report_data_by_params(queryset, filters):
    if filters:
        dept_ids = filters.get('deptid',[])
        dept_code = list(DeptMaster.objects.filter(dept_id__in = dept_ids).values_list('dept_code', flat=True))
        ccr_ids = filters.get('ccrid',[])
        ccr_names = list(CCRMaster.objects.filter(ccr_id__in = ccr_ids).values_list('ccr_name', flat=True))
        prod_buff_query = filters.get('pbsz',{})
        proc_buff_query = filters.get('pcbsz',{})
        orders_based_on_buffers = set()
        order_buffer_data = OrderBufferMapping.objects.values('order','buffer','buffer__buffer_size','buffer__buffer_type__buffer_type')
        if prod_buff_query:
            prod_buff_op = conditional_operators.get(prod_buff_query.get('op',None),None)
            prod_val = prod_buff_query.get('val',None)
            if prod_buff_op:
                orders_based_on_buffers.update(
                    data['order'] 
                    for data in order_buffer_data.filter(**{f'buffer__buffer_size__{prod_buff_op}': prod_val})
                )
        if proc_buff_query:
            proc_buff_op = conditional_operators.get(proc_buff_query.get('op',None),None)
            proc_val = proc_buff_query.get('val',None)
            if proc_buff_op:
                orders_based_on_buffers.update(data['order'] for data in order_buffer_data.filter(**{f'buffer__buffer_size__{proc_buff_op}': proc_val}))
        order_ids = filters.get('id',[])
        if orders_based_on_buffers:
            order_ids.extend(orders_based_on_buffers)
        order_filters = {
            'order_id': order_ids,  # List-based filter
            'line_id': filters.get('lid', []),  # List-based filter
            'ccr_name': ccr_names,  # List-based filter
            'cust_code': filters.get('cc', []),  # List-based filter
            'cust_name': filters.get('cn', []),  # List-based filter
            'plant_name': filters.get('pn', []),  # List-based filter
            'item_desc': filters.get('ide', {}),  # Text comparator filter
            'dept_code' : dept_code,
            'order_value' : filters.get('ov',{}),
            'order_type' : filters.get('ms',[]),
            'item_code' : filters.get('ic',[]),
            'dept_id': filters.get('deptid',[]),
            'major_r_id' : filters.get('majid',[]),
            'minor_r_id' : filters.get('minid',[]),
            'route_name' : filters.get('ro',[]),
        }
    if filters:
        return filter_data_by_params(queryset, order_filters)
    else:
        return queryset

def filer_order_wip_by_params(queryset,filters):
    if filters:
        order_filters = {
            'dept__dept_id': filters.get('deptid',[]),
            'item_code' : filters.get('ic',[]) # Text comparator filter
        }
    if filters:
        return filter_data_by_params(queryset, order_filters)
    else:
        return queryset

def get_weeks_in_month_till_date(to_date):
    year = to_date.year
    month = to_date.month
    day =  to_date.day

    # List to hold the weeks
    weeks = []
    
    # Loop through the days and create weeks until the given day
    week_start = 1
    week_horizon = 7
    while week_start <= day:
        week_end = min(week_start + week_horizon - 1, day)
        start_date = datetime(year, month, week_start)
        end_date = datetime(year, month, week_end)
        weeks.append((start_date, end_date))
        week_start += week_horizon

    if len(weeks) > 4:
        del weeks[-1]
    return weeks

def calculate_quartiles_and_whiskers(data):
    if data:
        sorted_data = np.sort(data)
        Q1 = np.percentile(sorted_data, 25)
        Q2 = np.median(sorted_data)
        Q3 = np.percentile(sorted_data, 75)
        IQR = Q3 - Q1
        lower_whisker = max(min(sorted_data), Q1 - 1.5 * IQR)
        upper_whisker = min(max(sorted_data), Q3 + 1.5 * IQR)
        return Q1, Q2, Q3, lower_whisker, upper_whisker
    else:
        None,None,None,None,None
        

def get_OTIF_status_of_order(pending_qty, order_close_date, order_due_date):

    flags = [DBR_Settings.delivery_tolerance, DBR_Settings.mfg_tolerance, DBR_Settings.unit_of_measurement]
    dbr_settings = DBRSettings.objects.filter(flag__in = flags).values('flag', 'value')

    delivery_tolerance = 0
    mfg_tolerance = 0

    for dbr_setting in dbr_settings:
        if dbr_setting['flag'] == DBR_Settings.delivery_tolerance:
            delivery_tolerance = int(dbr_setting['value'])
        elif dbr_setting['flag'] == DBR_Settings.mfg_tolerance:
            mfg_tolerance = int(dbr_setting['value'])

    pending_qty_as_per_mfg_tolerance = get_pending_qty_as_per_mfg_tolerance(mfg_tolerance, pending_qty)
    extend_of_delay = (order_close_date - order_due_date).days
    tag = 0
    # calculate tag value
    if extend_of_delay > delivery_tolerance and pending_qty > pending_qty_as_per_mfg_tolerance:
        tag = OTIFTags.OT_False_IF_False
    elif extend_of_delay <= delivery_tolerance and pending_qty <= pending_qty_as_per_mfg_tolerance:
        tag = OTIFTags.OT_True_IF_True
    elif extend_of_delay <= delivery_tolerance and pending_qty > pending_qty_as_per_mfg_tolerance:
        tag = OTIFTags.OT_True_IF_False
    elif extend_of_delay > delivery_tolerance and pending_qty <= pending_qty_as_per_mfg_tolerance:
        tag = OTIFTags.OT_False_IF_True
    else:
        tag = 0
    return tag

def get_pending_qty_as_per_mfg_tolerance(mfg_tolerance, pending_qty):
    pending_qty_as_per_mfg_tolerance = decimal.Decimal((mfg_tolerance/100)) * pending_qty
    return pending_qty_as_per_mfg_tolerance

def get_past_month_date(given_date):
    # Subtract one month using relativedelta
    past_month_date = given_date - relativedelta(months=1)
    return past_month_date

    
def get_item_batchsize(item_codes):
    batch_size_map = {}
    if item_codes:
        filter_condition = {'item_code__in' : item_codes}
    else:
        filter_condition= {}
    batchsize_itemcode_map = MasterItemProductionBatchsize.objects.filter(**filter_condition).values('item_code','batch_size')
    for data in batchsize_itemcode_map:
        if data['item_code'] not in batch_size_map:
            batch_size_map[data['item_code']] = data['batch_size']
    return batch_size_map

def filter_buffer_data_by_params(queryset, filters):
    conditional_operators = {
        'lt': 'lt',
        'lte': 'lte',
        'gt': 'gt',
        'gte': 'gte',
        'et': 'exact',
        'sw': 'istartswith',
        'ew': 'iendswith',
        'icontains': 'icontains',
    }
    filter_applied = False
    if filters:
        pbsz_data = filters.get('pbsz', None)
        pcbsz_data = filters.get('pcbsz', None)

        def build_filter_condition(buffer_type, data):
            op = data['op']
            val = data['val']
            lookup = conditional_operators.get(op)
            if lookup:
                return Q(
                    **{
                        f'buffer__buffer_type__buffer_type': buffer_type,
                        f'buffer__buffer_size__{lookup}': val,
                    }
                )
            return Q()

        if pbsz_data and not pcbsz_data:
            queryset = queryset.filter(build_filter_condition('prod', pbsz_data))
            filter_applied = True
        elif pcbsz_data and not pbsz_data:
            queryset = queryset.filter(build_filter_condition('proc', pcbsz_data))
            filter_applied = True
        elif pbsz_data and pcbsz_data:
            queryset = queryset.filter(
                build_filter_condition('prod', pbsz_data) |
                build_filter_condition('proc', pcbsz_data)
            )
            filter_applied = True
    return queryset,filter_applied

def get_daywise_coverage_history_orders_details(daywise_coverage_orders):
    daywise_order_ids = daywise_coverage_orders.values_list('order_id').distinct()
    daywise_line_ids = daywise_coverage_orders.values_list('line_id').distinct()

    # Query OrderData using the order_id and line_id from daywise_coverage_orders
    orders = OrderData.objects.filter(
    order_id__in=daywise_order_ids, line_id__in=daywise_line_ids
    ).values('order_id', 'line_id', 'total_qty', 'due_date', 'color', 'plant')

    # Query OrderData using the order_id and line_id from daywise_coverage_orders
    closed_orders = ClosedOrders.objects.filter(
    order_id__in=daywise_order_ids, line_id__in=daywise_line_ids
    ).values('order_id', 'line_id', 'total_qty', 'due_date', 'color', 'plant')

    # Combine results from OrderData and ClosedOrders into a QuerySet
    all_orders_with_details = orders.union(closed_orders)
    daywise_coverage_orders_dict = {f"{item['order_id']},{item['line_id']}": item for item in all_orders_with_details}

    for order in daywise_coverage_orders:
        okey = (order['order_id'], order['line_id'])
        if okey in daywise_coverage_orders_dict:
            order_details = daywise_coverage_orders_dict[okey]
            order['total_qty'] = order_details['total_qty']
            order['due_date'] = order_details['due_date']
            order['color'] = order_details['color']
            order['plant'] = order_details['plant']
    daywise_coverage_orders_with_updated_details = daywise_coverage_orders
    return daywise_coverage_orders_with_updated_details

# Function to handle "Prod_DDQ"
def get_orders_for_prod_ddq_data():
    return OrderData.objects.filter(vf_order_type=eVFOrderType.MTO.value)

# Function to handle "Proc_Material_Requirement"
def get_orders_for_proc_material_requirement_data(release_date):
    result = None
    if release_date:
        result = OrderData.objects.filter(planned_release_date__lte=release_date)
    return result

# Function to handle "Proc_Procurement_Planning"
def get_orders_for_proc_procurement_planning_data(release_date):
    result = None
    if release_date:
        result =  OrderData.objects.filter(actual_released_date__lte=release_date)
    return result

# Function to handle "Proc_Material_Coverage_For_OpenSO"
def get_orders_for_proc_material_coverage_for_openso_data():
    return OrderData.objects.filter(color__isnull=False)

# Function to handle "Proc_RM_PM_OrderWise"
def get_orders_for_proc_rm_pm_orderwise_data():
    return OrderData.objects.filter(
        is_rm_released=False,
        planned_release_date__lte=date.today() + timedelta(days=90)
    )

# Function to handle "Prod_Dynamic_Release_Management"
def get_orders_for_prod_dynamic_release_management_data(all_orders_flag):
    filters = {
        'is_rm_released': False,
        'due_date__isnull': False,
        'vf_order_type': eVFOrderType.MTO.value
    }

    filter_condition = {}
    
    if not all_orders_flag:
        excluded_order = ExcludedOrders.objects.values('order_id', 'line_item')
        excluded_oid = [data['order_id'] for data in excluded_order]
        excluded_lid = [data['line_item'] for data in excluded_order]
        filter_condition = {'order_id__in': excluded_oid, 'line_id__in': excluded_lid}
    
    return OrderData.objects.filter(**filters).exclude(**filter_condition)

# Function to handle "Open_SO_Details - Material_Coverage_for_Open_Sales_Order"
def get_orders_for_open_so_details_data(colors, s, e):
    today = timezone.now().date()
    start_date = today + timedelta(days=s)
    end_date = today + timedelta(days=e)

    queryset = OrderData.objects.filter(color__in=colors)
    
    # Apply additional filtering if White or Blue is in colors
    if eColors.WHITE.value in colors or eColors.BLUE.value in colors:
        queryset = queryset.filter(due_date__range=[start_date, end_date])

    return queryset

# Function to handle "Proc_Day_Wise_Coverage"
def get_orders_for_proc_day_wise_coverage_data(filter_for_daywise_coverage, filter_for_order_data):
    try:
        daywise_coverage_orders = None
        order_data_orders = None

        if filter_for_daywise_coverage:
            daywise_coverage_queryset = DaywiseCoverageHistory.objects.filter(planned_release_date__range=filter_for_daywise_coverage).values('order_id', 'line_id')

            daywise_order_ids = [order['order_id'] for order in daywise_coverage_queryset]
            daywise_line_ids = [order['line_id'] for order in daywise_coverage_queryset]

            order_data_from_daywise = OrderData.objects.filter(
                order_id__in=daywise_order_ids, line_id__in=daywise_line_ids
            ).values('order_id', 'line_id', 'item', 'plant', 'route', 'order_value', 'customer', 'major_reason', 'minor_reason', 'dept', 'vf_order_type', 'order_key', 'order_attributes', 'line_order_attributes')

            closed_orders_from_daywise = ClosedOrders.objects.filter(
                order_id__in=daywise_order_ids, line_id__in=daywise_line_ids
            ).values('order_id', 'line_id', 'item', 'plant', 'route', 'order_value', 'customer', 'major_reason', 'minor_reason', 'dept', 'vf_order_type', 'order_key', 'order_attributes', 'line_order_attributes')

            daywise_coverage_orders = order_data_from_daywise.union(closed_orders_from_daywise)

        if filter_for_order_data:
            order_data_orders = OrderData.objects.filter(planned_release_date__range=filter_for_order_data).values('order_id', 'line_id', 'item', 'plant', 'route', 'order_value', 'customer', 'major_reason', 'minor_reason', 'dept', 'vf_order_type', 'order_key', 'order_attributes', 'line_order_attributes')

        # Combine the two QuerySets if both exist
        if order_data_orders and daywise_coverage_orders:
            all_orders = daywise_coverage_orders.union(order_data_orders)
        elif order_data_orders and not daywise_coverage_orders:
            all_orders = order_data_orders
        else:
            all_orders = daywise_coverage_orders

        return all_orders
    
    except Exception as e:
        print(str(e))

def get_colors_and_range(request):
    colors = request.GET.get('Color', '').split(',') if request.GET.get('Color') else []
    s = int(request.GET.get('S', 0))
    e = int(request.GET.get('E', 0))
    return colors, s, e

# Function to get the all_orders_flag from the request
def get_all_orders_flag(request):
    all_orders_flag = request.GET.get('ao')
    
    if all_orders_flag is not None and all_orders_flag.isdigit():
        all_orders_flag = bool(int(all_orders_flag))
    else:
        all_orders_flag = False
    
    return all_orders_flag

#function to handle "Prod_FullKit_Assignment"
def get_fullkit_assignment_data():
    return OrderData.objects.filter(is_rm_released=False, route__isnull = False)

def get_filter_condition_toapply(request):
    isAssigned = request.GET.get('isAssigned') 

    if not bool(int(isAssigned)):
        filter_condition = {'major_reason__isnull': True}
        filter_history_condition = {'major_reason__isnull' : True}
    else:
        filter_condition = {} 
        filter_history_condition = {}

    return filter_condition, filter_history_condition

def get_horizon_date(request):
    rm_horizon = request.GET.get('rm_horizon')
    rm_flag = False
    if rm_horizon:
        rm_flag = True
    sup_horizon = request.GET.get('supplier_horizon')
    horizon_date = date.today() + timedelta(days=int(rm_horizon if rm_flag else sup_horizon))
    return horizon_date

def get_expiditing_rm_supplier_data(horizon_date):
    result = None
    if horizon_date:
        result = OrderData.objects.filter(planned_release_date__lte=horizon_date, planned_release_date__gte=date.today(), is_rm_released=False)
    return result

def get_prod_overall_bm_report():
    order_data = None
    overall_bm_report_order_keys = OverallBMReport.objects.values_list('order_key', flat=True)
    order_data = OrderData.objects.filter(order_key__in=overall_bm_report_order_keys)
    return order_data

def get_prod_stpl_and_fullkits():
    stpl_orders = OrderData.objects.filter(is_rm_released = True)
    return stpl_orders

def get_prod_order_at_risk():
    order_data = OrderData.objects.filter(color__in = [eColors.RED.value, eColors.BLACK.value]).exclude(major_reason_id__isnull=True, minor_reason_id__isnull=True)
    return order_data

def get_prod_order_balance():
    order_data = OrderData.objects.filter(is_line_finished = False, is_rm_released = True, trailing_dept__isnull=False)
    return order_data

def get_poogi_lead_time():
    closed_orders = None
    today = date.today()
    three_months_ago_date = today - relativedelta(months=3)
    three_months_ago_date = three_months_ago_date.replace(day=1)
    closed_orders = ClosedOrders.objects.filter(
        actual_released_date__isnull=False,
        closure_date__range=[three_months_ago_date, today])
    return closed_orders

def get_poogi_otif_analysis():
    closed_orders = None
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

    closed_orders = ClosedOrders.objects.filter(closure_date__range=[from_date, to_date])
    return closed_orders

def get_poogi_trend_of_failure_reasons():
    closed_orders = []
    todays_date = datetime.now().date()
    first_day_of_current_month = todays_date.replace(day=1)
    first_day_of_initial_past_month = first_day_of_current_month - relativedelta(months=4)
    closed_orders = ClosedOrders.objects.filter(closure_date__range = [first_day_of_initial_past_month, todays_date]).exclude(major_reason_id__isnull=True, minor_reason_id__isnull=True)
    return closed_orders

def get_poogi_top_failure_reasons():
    closed_orders = []
    closed_orders = ClosedOrders.objects.exclude(major_reason_id__isnull=True, minor_reason_id__isnull=True)
    return closed_orders

def get_poogi_reason_for_delayed_orders(order_filter_conditions, closed_order_filter_conditions):
    order_color = [eColors.BLACK.value]
    order_data  = OrderData.objects.filter(**order_filter_conditions,color__in = order_color).values(
            'order_id', 'line_id', 'item', 'plant', 'route', 'order_value',
            'customer', 'major_reason', 'minor_reason', 'dept', 'vf_order_type',
            'order_key', 'order_attributes', 'line_order_attributes', 'order_type'
        )
    closed_order_data = ClosedOrders.objects.filter(**closed_order_filter_conditions,color__in = order_color).values(
            'order_id', 'line_id', 'item', 'plant', 'route', 'order_value',
            'customer', 'major_reason', 'minor_reason', 'dept', 'vf_order_type',
            'order_key', 'order_attributes', 'line_order_attributes', 'order_type'
        )
    
    order_data_list = list(order_data)
    closed_order_data_list = list(closed_order_data)
    order_data_list.extend(closed_order_data_list)
    return order_data_list
    
def get_date_range_for_proc_day_wise_coverage(request):
    from_date = None
    to_date = None
    filter_for_order_data = []
    filter_for_daywise_coverage = []

    if request.GET.get('FromDate') and request.GET.get('ToDate'):
        from_date = datetime.strptime(request.GET.get('FromDate'), "%Y-%m-%d").date()
        to_date = datetime.strptime(request.GET.get('ToDate'), "%Y-%m-%d").date()

        todays_date = datetime.now().date()
        next_day = (todays_date + timedelta(days=1)).strftime("%Y-%m-%d")

        if from_date < todays_date and to_date < todays_date: # past-past
            filter_for_daywise_coverage = [from_date,to_date]
            filter_for_order_data = None  
        elif from_date == todays_date and to_date > todays_date: # present-future
            filter_for_daywise_coverage = [from_date,todays_date]
            filter_for_order_data = [next_day, to_date]
        elif from_date < todays_date and to_date == todays_date: # past-present
            filter_for_daywise_coverage = [from_date, to_date]
            filter_for_order_data = None  
        elif from_date > todays_date and to_date > todays_date: # future-future
            filter_for_daywise_coverage = None
            filter_for_order_data = [from_date, to_date]
        elif from_date < todays_date and to_date > todays_date: # past-future
            filter_for_daywise_coverage = [from_date,todays_date]
            filter_for_order_data = [next_day, to_date]
    
    return filter_for_daywise_coverage, filter_for_order_data


# Main function to get order data based on page_name
def get_order_data(page_name, request, release_date=None):

    colors, s, e = None, None, None
    all_orders_flag = None
    horizon_date = None
    order_filter_conditions = None
    closed_order_filter_conditions = None

    # Map page_name to corresponding function
    page_name_func_mapping = {
        ePageName.PROD_DDQ.value: get_orders_for_prod_ddq_data,
        ePageName.PROC_MATERIAL_REQUIREMENT.value: lambda: get_orders_for_proc_material_requirement_data(release_date),
        ePageName.PROC_PROCUREMENT_PLANNING.value: lambda: get_orders_for_proc_procurement_planning_data(release_date),
        ePageName.PROC_MATERIAL_COVERAGE_FOR_OPENSO.value: get_orders_for_proc_material_coverage_for_openso_data,
        ePageName.PROC_RM_PM_ORDERWISE.value: get_orders_for_proc_rm_pm_orderwise_data,
        ePageName.PROD_DYNAMIC_RELEASE_MANAGEMENT.value: lambda: get_orders_for_prod_dynamic_release_management_data(all_orders_flag),
        ePageName.MATERIAL_COVERAGE_FOR_OPEN_SO.value: lambda: get_orders_for_open_so_details_data(colors, s, e),
        ePageName.PROD_FULLKIT_ASSIGNMENT.value: get_fullkit_assignment_data,
        ePageName.PROC_EXPEDITING_RM_AND_SUPPLIERS.value: lambda: get_expiditing_rm_supplier_data(horizon_date),
        ePageName.PROD_OVERALL_BMREPORT.value: get_prod_overall_bm_report,
        ePageName.PROD_STPL_AND_FULLKITS.value: get_prod_stpl_and_fullkits,
        ePageName.PROD_ORDER_AT_RISK.value: get_prod_order_at_risk,
        ePageName.PROD_ORDER_BALANCE.value: get_prod_order_balance,
        ePageName.POOGI_REASON_FOR_DELAYED_ORDERS.value: lambda: get_poogi_reason_for_delayed_orders(order_filter_conditions, closed_order_filter_conditions),
        ePageName.POOGI_LEAD_TIME.value: get_poogi_lead_time,
        ePageName.POOGI_OTIF_ANALYSIS.value: get_poogi_otif_analysis,
        ePageName.POOGI_OTandIF_ANALYSIS.value: get_poogi_otif_analysis,
        ePageName.PROD_DEPT_WISE_BM_REPORT.value: get_prod_overall_bm_report,
        ePageName.POOGI_TREND_OF_FAILURE_REASONS.value: get_poogi_trend_of_failure_reasons,
        ePageName.POOGI_TOP_FAILURE_REASONS.value: get_poogi_top_failure_reasons,
        # ePageName.PROC_DAY_WISE_COVERAGE.value: lambda: get_orders_for_proc_day_wise_coverage_data(filter_for_daywise_coverage, filter_for_order_data)
    }

    # Fetch colors, s, e values from request
    if page_name == ePageName.MATERIAL_COVERAGE_FOR_OPEN_SO.value:
        colors, s, e = get_colors_and_range(request)
    
    # Fetch all_orders
    if page_name == ePageName.PROD_DYNAMIC_RELEASE_MANAGEMENT.value:
        all_orders_flag = get_all_orders_flag(request)

    # Fetch sup_horizon and rm_horizon
    if page_name == ePageName.PROC_EXPEDITING_RM_AND_SUPPLIERS.value:
        horizon_date = get_horizon_date(request)

    if page_name == ePageName.POOGI_REASON_FOR_DELAYED_ORDERS.value:
        order_filter_conditions, closed_order_filter_conditions = get_filter_condition_toapply(request)

    # Initialize date variables for "Proc_Day_Wise_Coverage"
    # filter_for_daywise_coverage, filter_for_order_data = get_date_range_for_proc_day_wise_coverage(request) if page_name == "Proc_Day_Wise_Coverage" else (None, None)

    # Fetch the function based on page_name
    order_data_func = page_name_func_mapping.get(page_name)

    if order_data_func:
        orders = order_data_func()
    else:
        orders = OrderData.objects.all()

    # Return data based on page_name
    if page_name in {ePageName.PROC_DAY_WISE_COVERAGE.value, ePageName.POOGI_REASON_FOR_DELAYED_ORDERS.value}:
        return orders

    return orders.values(
        'order_id', 'line_id', 'item', 'plant', 'route', 'order_value',
        'customer', 'major_reason', 'minor_reason', 'dept', 'vf_order_type',
        'order_key', 'order_attributes', 'line_order_attributes', 'order_type'
    )


def filter_closed_orders_data_by_params(queryset, filters):
    if filters:
        prod_buff_query = filters.get('pbsz',{})
        proc_buff_query = filters.get('pcbsz',{})
        orders_based_on_buffers = set()
        order_buffer_data = OrderBufferMapping.objects.values('order__order_id','buffer','buffer__buffer_size','buffer__buffer_type__buffer_type')
        
        if prod_buff_query:
            prod_buff_op = conditional_operators.get(prod_buff_query.get('op',None),None)
            prod_val = prod_buff_query.get('val',None)
            if prod_buff_op:
                orders_based_on_buffers.update(
                    data['order__order_id'] 
                    for data in order_buffer_data.filter(**{f'buffer__buffer_size__{prod_buff_op}': prod_val}))
                
        if proc_buff_query:
            proc_buff_op = conditional_operators.get(proc_buff_query.get('op',None),None)
            proc_val = proc_buff_query.get('val',None)
            if proc_buff_op:
                orders_based_on_buffers.update(
                    data['order__order_id'] 
                    for data in order_buffer_data.filter(**{f'buffer__buffer_size__{proc_buff_op}': proc_val}))
                
        order_ids = filters.get('id',[])
        if orders_based_on_buffers:
            order_ids.extend(orders_based_on_buffers)

        order_filters = {
            'oid': order_ids,  # List-based filter
            'lid': filters.get('lid', []),  # List-based filter
            'ccr': filters.get('ccrid', []),  # List-based filter
            'cc': filters.get('cc', []),  # List-based filter
            'cn': filters.get('cn', []),  # List-based filter
            'plnt': filters.get('pn', []),  # List-based filter
            'id': filters.get('ide', {}),  # Text comparator filter
            'dept' : filters.get('deptid',[]),
            'ov' : filters.get('ov',{}),
            'ot' : filters.get('ms',[]),
            'ic' : filters.get('ic',[])
        }
    if filters:
        return filter_data_by_params(queryset, order_filters, conditional_operators)
    else:
        return queryset

# def ExcelExportData(data, report_name, headers=None):
#     engine_value = 'xlsxwriter'
#     df = pd.DataFrame()
#     if headers:
#         for header in headers:
#             scc = header['scc']
#             hd = header['hd']
#             df[hd] = [row_data.get(scc, "") for row_data in data]

#     color_column_name = "Color Priority"
#     if color_column_name in df.columns:
#         def clean_color_priority(val):
#             if isinstance(val, list) and isinstance(val[0], dict):
#                 if all(percent == 0 for percent in val[0].values()):
#                     return ""
#             return val

#         df[color_column_name] = df[color_column_name].apply(clean_color_priority)

#     output = BytesIO()
#     report_name = report_name[:31]
#     writer = pd.ExcelWriter(output, engine=engine_value)
#     df.to_excel(writer, sheet_name=report_name, index=False)

#     workbook = writer.book
#     worksheet = writer.sheets[report_name]

#     COLOR_MAP = {
#         'R': 'red',
#         'G': 'green',
#         'B': 'black',
#         'Y': 'yellow',
#         'W': 'gray',  
#         'Bl': 'blue'
#     }

#     if color_column_name in df.columns:
#         col_index = df.columns.get_loc(color_column_name)

#         for row_idx, color_data in enumerate(df[color_column_name], start=1):
#             if isinstance(color_data, list) and isinstance(color_data[0], dict):
#                 color_dict = color_data[0]
#                 if all(percent == 0 for percent in color_dict.values()):
#                     worksheet.write(row_idx, col_index, "")
#                 else:
#                     total_blocks = 10
#                     blocks = []
#                     for color_key, percent in color_dict.items():
#                         if color_key in COLOR_MAP and percent > 0:
#                             num_blocks = round((percent / 100) * total_blocks)
#                             fmt = workbook.add_format({
#                                 'font_color': COLOR_MAP[color_key],
#                                 'bold': True
#                             })
#                             blocks.extend([fmt, '█'] * num_blocks)
#                     if blocks:
#                         worksheet.write_rich_string(row_idx, col_index, *blocks)
#                     else:
#                         worksheet.write(row_idx, col_index, "")
#             elif isinstance(color_data, str):
#                 try:
#                     color_lower = color_data.lower()
#                     bg_color = color_lower if color_lower != 'w' else 'gray'
#                     font_color = 'white' if color_lower in ['black', 'red', 'blue'] else 'black'
#                     if len(color_lower.strip()) < 1:
#                         bg_color= 'white'
#                     cell_format = workbook.add_format({
#                         'bg_color': bg_color,
#                         'font_color': font_color,
#                         'align': 'center'
#                     })
#                     worksheet.write(row_idx, col_index, color_data, cell_format)
#                 except Exception:
#                     worksheet.write(row_idx, col_index, color_data)
#             else:
#                 worksheet.write(row_idx, col_index, "")

#     writer.close()
#     output.seek(0)
#     response = FileResponse(output, as_attachment=True, filename=f"{report_name}.xlsx")
#     response['Content-Type'] = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
#     response['Content-Disposition'] = f'attachment; filename="{report_name}.xlsx"'
#     return response


def ExcelExportData(data, report_name, headers=None):
    engine_value = 'xlsxwriter'
    df = pd.DataFrame()
    color_headers = {header['hd']: header for header in headers if header.get('isColor', False)}
    if headers:
        for header in headers:
            scc = header['scc']
            hd = header['hd']
            df[hd] = [row_data.get(scc, "") for row_data in data]

    for hd in color_headers.keys():
        if hd in df.columns:
            def clean_color_priority(val):
                if isinstance(val, list) and isinstance(val[0], dict):
                    if all(percent == 0 for percent in val[0].values()):
                        return ""
                return val

            df[hd] = df[hd].apply(clean_color_priority)

    output = BytesIO()
    report_name = report_name[:31]
    writer = pd.ExcelWriter(output, engine=engine_value)
    df.to_excel(writer, sheet_name=report_name, index=False)

    workbook = writer.book
    worksheet = writer.sheets[report_name]

    COLOR_MAP = {
        'R': 'red',
        'G': 'green',
        'B': 'black',
        'Y': 'yellow',
        'W': 'gray',
        'Bl': 'blue'
    }

    for hd, header in color_headers.items():
        col_index = df.columns.get_loc(hd)

        for row_idx, row_data in enumerate(data, start=1):
            color_value = next((row_data.get(key) for key in ['cp', 'cl', 'clr'] if row_data.get(key) is not None), None)
            display_value = row_data.get(header['scc'], "")

            if isinstance(color_value, list) and len(color_value) > 0 and isinstance(color_value[0], dict):
                color_dict = color_value[0]

                total_blocks = 10
                blocks = []

                for color_key, percent in color_dict.items():
                    if color_key in COLOR_MAP and percent > 0:
                        num_blocks = round((percent / 100) * total_blocks)
                        fmt = workbook.add_format({
                            'font_color': COLOR_MAP[color_key],
                            'bold': True
                        })
                        blocks.extend([fmt, '█'] * num_blocks)

                if blocks:
                    worksheet.write_rich_string(row_idx, col_index, *blocks)
                else:
                    worksheet.write(row_idx, col_index, "")
            elif isinstance(color_value, str):
                try:
                    bg_color = color_value.lower()
                    if bg_color == 'w':
                        bg_color = 'gray'
                    font_color = 'white' if bg_color in ['black', 'blue', 'red'] else 'black'
                    cell_format = workbook.add_format({
                        'bg_color': bg_color,
                        'font_color': font_color,
                        'align': 'center'
                    })
                    worksheet.write(row_idx, col_index, display_value, cell_format)
                except Exception:
                    worksheet.write(row_idx, col_index, display_value)
            else:
                worksheet.write(row_idx, col_index, display_value)

    writer.close()
    output.seek(0)
    response = FileResponse(output, as_attachment=True, filename=f"{report_name}.xlsx")
    response['Content-Type'] = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    response['Content-Disposition'] = f'attachment; filename="{report_name}.xlsx"'
    return response
  
def comparater_for_numeric_field(field_value,val,filtered_data,record,op):
    if op == 'et':
        if field_value == val:
            filtered_data.append(record)
    elif op == 'lt':  
        if field_value < val:
            filtered_data.append(record)
    elif op == 'lte':  # Less than or equal to
        if field_value <= val:
            filtered_data.append(record)
    elif op == 'gt':  # Greater than
        if field_value > val:
            filtered_data.append(record)
    elif op == 'gte':  # Greater than or equal to
        if field_value >= val:
            filtered_data.append(record)  
    return filtered_data              

def apply_filter_condtion_to_dict_data(data, attribute_name, attribute_condtion):
    op = attribute_condtion.get('op')
    val = attribute_condtion.get('val')
    lookup = conditional_operators.get(op)
    numeric_comparator = ['et','lt','gt','gte','lte']
    if not attribute_condtion:
        return data

    filtered_data = []

    if lookup and val is not None:
        for record in data:
            if attribute_name not in record:
                continue
            
            field_value = record.get(attribute_name, None)

            if field_value is not None:
                is_field_value_numeric = str(field_value).replace('.', '', 1).isdigit()
                is_val_numeric = str(val).replace('.', '', 1).isdigit()
                if op == 'net':  
                    if field_value != val:
                        filtered_data.append(record)
                elif op == 'dnc':  
                    if val.lower() not in str(field_value).lower():
                        filtered_data.append(record)
                elif op == 'dsw':  
                    if not str(field_value).lower().startswith(val.lower()):
                        filtered_data.append(record)
                elif op == 'dew':  
                    if not str(field_value).lower().endswith(val.lower()):
                        filtered_data.append(record)
                elif op == 'hv':  
                    if field_value is not None:
                        filtered_data.append(record)
                elif is_field_value_numeric or is_val_numeric and lookup in numeric_comparator:
                    field_value = float(field_value) if '.' in str(field_value) else int(field_value)
                    val = float(val) if '.' in str(val) else int(val)
                    filtered_data = comparater_for_numeric_field(field_value,val,filtered_data,record,op)
                else:
                    field_value = str(field_value)
                    if lookup == 'exact' and field_value.lower() == val.lower():
                        filtered_data.append(record)
                    elif lookup == 'icontains' and val.lower() in field_value.lower():
                        filtered_data.append(record)
                    elif lookup == 'istartswith' and field_value.lower().startswith(val.lower()):
                        filtered_data.append(record)
                    elif lookup == 'iendswith' and field_value.lower().endswith(val.lower()):
                        filtered_data.append(record)
    return filtered_data

def filter_attribute_data_by_params(data , filters):
    active_attributes = set(AttributeConfiguration.objects.filter(is_active = True).values_list('short_name', flat= True))
    if filters:
            for key,value in filters.items():
                if key in active_attributes:
                    data = apply_filter_condtion_to_dict_data(data, key, value)
    return data

def getOTIFStatusValue(tag):
    match tag:
        case OTIFTags.OT_False_IF_False:
            return "OT Fail and IF Fail"
        case OTIFTags.OT_True_IF_True:
            return "OT Pass and IF Pass"
        case OTIFTags.OT_True_IF_False:
            return "OT Pass and IF Fail"
        case OTIFTags.OT_False_IF_True:
            return "OT Fail and IF Pass"
        case _:
            return "Invalid tag value"

def GetUserDetails(data):
    product_permissions = data.get('product_permissions')
    location_permissions = data.get('location_permissions')
    is_admin = data.get('user').get('is_admin')
    return product_permissions,location_permissions,is_admin

def filter_data_with_attached_permissions(queryset, filter_conditions):
    if filter_conditions:
        logger.debug("Applying attached permissions filter with conditions")
        model_fields = {f.name: f for f in queryset.model._meta.get_fields()}
        for column_name, column_data in filter_conditions.items():
            if column_name in model_fields and isinstance(model_fields[column_name], JSONField):
                for key, value_list in column_data.items():
                    if isinstance(value_list, list):
                        queryset = queryset.filter(**{f'{column_name}__{key}__in': value_list})
                    else:
                        queryset = queryset.filter(**{f'{column_name}__{key}': value_list})
            elif column_name not in model_fields:
                for key, value_list in column_data.items():
                    if isinstance(value_list, list) and key in model_fields:
                        queryset = queryset.filter(**{f'{key}__in': value_list})
        
        if queryset.exists():
            logger.debug("Filtered queryset exists")
            return queryset
        else:
            logger.debug("Filtered queryset does not exist")
            return queryset.none()
    else:
        logger.debug("No filter conditions provided")
        return queryset.none()

def DataPermissionFilter(queryset, product_permission, location_permission, is_admin=False):
    data_permission_enabled_flag = DBRSettings.objects.get(flag = DBR_Settings.is_data_permission_enabled)
    if not data_permission_enabled_flag:
        return queryset

    if data_permission_enabled_flag.value == '1' or data_permission_enabled_flag.value == 'True':
        logger.debug("Data permission is enabled for this site.")
        data_permission_enabled_flag = True
    else:
        logger.debug("Data permission is not enabled for this site.")
        data_permission_enabled_flag = False

    if is_admin or not data_permission_enabled_flag:
        logger.info("Skipping permission filter for admin user or for the site where data permission is not enabled.")
        return queryset

    generated_permissions = DataPermissionGenerator(product_permission, location_permission)

    if generated_permissions:
        queryset = filter_data_with_attached_permissions(queryset, generated_permissions)
        return queryset
    else:
        logger.warning("No permissions generated.")
        return None


def DataPermissionGenerator(product_permission, location_permission):
    permission_levels = {
        1: PermissionLevel.Level1,
        2: PermissionLevel.Level2,
        3: PermissionLevel.Level3
    }
    all_permissions_id = []
    
    if isinstance(product_permission, list) and isinstance(location_permission, list):
        all_permissions_id = product_permission + location_permission
    logger.debug("Permission ids for product and location")
    
    permission_details = MTOPermissionDetails.objects.filter(permission_details_id__in=list(all_permissions_id)).values()
    permission_type = permission_details.values_list('mto_permission_type_id', flat=True).distinct()
    
    logger.debug("mto permission details has been fetched")
    
    permissionn_type_master_data = MTOPermissionType.objects.values()
    permission_type_map_master_map = {data['type_id']: data for data in permissionn_type_master_data}
    permission_details_with_type_map = {}

    logger.debug("mto permission type details has been fetched")

    for permission in permission_details:
        if permission['mto_permission_type_id'] not in permission_details_with_type_map:
            permission_details_with_type_map[permission['mto_permission_type_id']] = []
        permission_details_with_type_map[permission['mto_permission_type_id']].append(permission)
    
    if permission_type:
        permission_headers = MTOPermissionHeader.objects.filter(mto_permission_type__in=permission_type).values(
            'mto_permission_type_id', 'header_name', 'mapped_attribute', 'level').order_by('level')
        permission_header_map = {}
        
        for header in permission_headers:
            if header['mto_permission_type_id'] not in permission_header_map:
                permission_header_map[header['mto_permission_type_id']] = []
            permission_header_map[header['mto_permission_type_id']].append(header['mapped_attribute'])
        
        permission_header_with_data_list = {}
        
        for permission_id, permission_headers in permission_header_map.items():
            attribute_type = permission_type_map_master_map.get(permission_id).get('mapped_attribute_type')
            if attribute_type not in permission_header_with_data_list:
                permission_header_with_data_list[attribute_type] = {}
            for index, header in enumerate(permission_headers):
                if header not in permission_header_with_data_list[attribute_type]:
                    permission_header_with_data_list[attribute_type][header] = []
                permission_details_data_list = permission_details_with_type_map.get(permission_id)
                data_set = set()
                for data in permission_details_data_list:
                    if data[permission_levels.get(index + 1).value] is not None:
                        if data[permission_levels.get(index + 1).value].isdigit():
                            data_set.add(int(data[permission_levels.get(index + 1).value]))
                        elif check_floating(data[permission_levels.get(index + 1).value]):
                            data_set.add(float(data[permission_levels.get(index + 1).value]))
                        elif data[permission_levels.get(index + 1).value].lower() == 'true':
                            data_set.add(True)
                        elif data[permission_levels.get(index + 1).value].lower() == 'false':
                            data_set.add(False)
                        else:
                            data_set.add(data[permission_levels.get(index + 1).value])
                permission_header_with_data_list[attribute_type][header] = list(data_set)
        
        logger.info("Generated permission  details with header and its  data for filtering")
        return permission_header_with_data_list
    else:
        logger.warning("No permission types found.")
        return {}

def check_floating(value):
    try:
        float(value)
        return True
    except ValueError:
        return False

def sort_color_priority(entry):
    cp_dict = entry["cp"][0]  # Extract color percentages
    color_order = ["B", "R", "Y", "G", "W", "Bl"]  # Define priority order

    # Step 1: Determine the highest priority color present
    color_priority = next((i for i, color in enumerate(color_order) if cp_dict.get(color, 0) > 0), len(color_order))

    # Step 2: Sort by color priority, then by percentage within the same priority
    color_values = tuple(-cp_dict.get(color, 0) for color in color_order)

    return (color_priority, color_values)


def DataPermissionFilterForOrderData(queryset,product_permission,location_permission, is_admin=False , closed_order=False):
    data_permission_enabled_flag = DBRSettings.objects.get(flag = DBR_Settings.is_data_permission_enabled)
    if not data_permission_enabled_flag:
        return queryset
        
    if data_permission_enabled_flag.value == '1' or data_permission_enabled_flag.value == 'True':
        logger.debug("Data permission is enabled for this site.")
        data_permission_enabled_flag = True
    else:
        logger.debug("Data permission is not enabled for this site.")
        data_permission_enabled_flag = False

    if is_admin or not data_permission_enabled_flag:
        logger.info("Skipping permission filter for admin user or for the site where data permission is not enabled.")
        return queryset
    
    generated_permissions = DataPermissionGenerator(product_permission, location_permission)
    
    if generated_permissions and not closed_order:
        queryset = filter_order_data_with_attached_permissions(queryset, generated_permissions)
        return queryset
    elif generated_permissions and closed_order:
        queryset = filter_closed_order_data_with_attached_permissions(queryset, generated_permissions)
        return queryset
    else:
        logger.warning("No permissions generated.")
        return None

def filter_order_data_with_attached_permissions(queryset, filter_conditions):
    if filter_conditions:
        logger.debug("Applying attached permissions filter with conditions")
        model_fields = {f.name: f for f in queryset.model._meta.get_fields()}
        for column_name, column_data in filter_conditions.items():
            if column_name in model_fields and isinstance(model_fields[column_name], JSONField):
                for key, value_list in column_data.items():
                    if isinstance(value_list, list):
                        queryset = queryset.filter(**{f'{column_name}__{key}__in': value_list})
                    else:
                        queryset = queryset.filter(**{f'{column_name}__{key}': value_list})
            else:
                dept_ids = []
                if 'dept_code' in column_data:
                    dept_codes = column_data.get('dept_code',None)
                    if dept_codes:
                        dept_ids = DeptMaster.objects.filter(dept_code__in  = dept_codes).values_list('dept_id',flat=True)
                        dept_ids = list(dept_ids)
                order_filters = {
                    'order_id': column_data.get('order_id',[]),  # List-based filter
                    'line_id': column_data.get('line_id', []),  # List-based filter
                    'ccr__ccr_name': column_data.get('ccr_name', []),  # List-based filter
                    'customer__cust_name': column_data.get('cust_name', []),
                    'customer__cust_code' : column_data.get('cust_code',[]),  # List-based filter
                    'plant__plant_name': column_data.get('plant_name', []),  # List-based filter
                    'item__item_description': column_data.get('item_desc', {}),  # Text comparator filter
                    'dept__dept_id' : dept_ids,
                    'order_value' : column_data.get('order_value',{}),
                    'item__item_code' : column_data.get('item_code',[])
                }
                if order_filters:
                    queryset = filter_data_by_params(queryset , order_filters)
        if queryset.exists():
            logger.debug("Filtered queryset exists")
            return queryset
        else:
            logger.debug("Filtered queryset does not exist")
            return queryset.none()
    else:
        logger.debug("No filter conditions provided")
        return queryset.none()

def filter_closed_order_data_with_attached_permissions(queryset, filter_conditions):
    if filter_conditions:
        logger.debug("Applying attached permissions filter with conditions")
        model_fields = {f.name: f for f in queryset.model._meta.get_fields()}
        for column_name, column_data in filter_conditions.items():
            if column_name in model_fields and isinstance(model_fields[column_name], JSONField):
                for key, value_list in column_data.items():
                    if isinstance(value_list, list):
                        queryset = queryset.filter(**{f'{column_name}__{key}__in': value_list})
                    else:
                        queryset = queryset.filter(**{f'{column_name}__{key}': value_list})
            else:
                dept_ids = []
                if 'dept_code' in column_data:
                    dept_codes = column_data.get('dept_code',None)
                    if dept_codes:
                        dept_ids = DeptMaster.objects.filter(dept_code__in  = dept_codes).values_list('dept_id',flat=True)
                        dept_ids = list(dept_ids)
                order_filters = {
                    'oid': column_data.get('order_id',[]),  # List-based filter
                    'lid': column_data.get('line_id', []),  # List-based filter
                    'ccr': column_data.get('ccr_name', []),  # List-based filter
                    'cc': column_data.get('cust_code',[]),  # List-based filter
                    'cn': column_data.get('cust_name', []),  # List-based filter
                    'plnt': column_data.get('plant_name', []),  # List-based filter
                    'id': column_data.get('item_desc', {}), # Text comparator filter
                    'dept' : dept_ids,
                    'ov' : column_data.get('order_value',{}),
                    'ic' : column_data.get('item_code',[])
                }
                if order_filters:
                    queryset = filter_data_by_params(queryset , order_filters)
        if queryset.exists():
            logger.debug("Filtered queryset exists")
            return queryset
        else:
            logger.debug("Filtered queryset does not exist")
            return queryset.none()
    else:
        logger.debug("No filter conditions provided")
        return queryset.none()

def get_color_mapping():
    color_mapping = {"Black":"B", "Red": "R", "Yellow": "Y", "Green": "G","White": "W", "Blue":"Bl"}
    return color_mapping


def get_OTIF_status_of_order(ot_tag, if_tag):
    tag = OTIFTags.OTIFNone
    if ot_tag == False and if_tag == False:
        tag = OTIFTags.OT_False_IF_False
    elif ot_tag == True and if_tag == True:
        tag = OTIFTags.OT_True_IF_True
    elif ot_tag == True and if_tag == False:
        tag = OTIFTags.OT_True_IF_False
    elif ot_tag == False and if_tag == False:
        tag = OTIFTags.OT_False_IF_True
    return tag

def get_range_index(value, ranges):
    for idx, (key, range_value) in enumerate(ranges.items(), start=1):
        if range_value['low'] <= value <= range_value['high']:
            return key
    return None
    