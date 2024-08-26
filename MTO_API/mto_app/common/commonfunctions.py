import calendar
from datetime import datetime, timedelta
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework import status
import math
from mto_app.models import *
import logging
import re
import numpy as np
from django.db.models import Q

from mto_app.utils import OTIFTags

logger = logging.getLogger(__name__)

class CustomPagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = 'page_size'
    max_page_size = 1000

    def get_paginated_response(self, data, msg, status_code):
        total_pages = math.ceil(self.page.paginator.count / self.page_size)

        return api_response(
            data={
                'links': {
                    'next': self.get_next_link(),
                    'previous': self.get_previous_link()
                },
                'count': self.page.paginator.count,
                'nop': total_pages,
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
        else:
            queryset = queryset.filter(**{f'{field_name}__{lookup}': val})
    
    return queryset


def filter_data_by_params(queryset, filters, conditional_operators):
    for field_name, filter_data in filters.items():
        if isinstance(filter_data, list) and filter_data:
            queryset = queryset.filter(**{f'{field_name}__in': filter_data})
        elif isinstance(filter_data, dict) and filter_data:  # Apply conditional operators
            queryset = apply_filter_condition(queryset, field_name, filter_data, conditional_operators)
    return queryset

def filter_order_data_by_params(queryset, filters):
    conditional_operators = {
        'lt': 'lt',
        'lte': 'lte',
        'gt': 'gt',
        'gte': 'gte',
        'sw': 'istartswith',
        'ew': 'iendswith',
        'et': 'exact',
        'cn': 'icontains',
    }
    if filters:
        order_filters = {
            'order_id': filters.get('id', []),  # List-based filter
            'line_id': filters.get('lid', []),  # List-based filter
            'ccr__ccr_id': filters.get('ccrid', []),  # List-based filter
            'customer__cust_code': filters.get('cc', []),  # List-based filter
            'customer__cust_name': filters.get('cn', []),  # List-based filter
            'plant__plant_name': filters.get('pn', []),  # List-based filter
            'item__item_description': filters.get('ide', {}),  # Text comparator filter
            'dept__dept_id' : filters.get('deptid',[]),
            'order_value' : filters.get('ov',{}),
            'vf_order_type' : filters.get('ms',[]),
            'item__item_code' : filters.get('ic',[])
        }
    if filters:
        return filter_data_by_params(queryset, order_filters, conditional_operators)
    else:
        queryset


def filter_overall_bm_report_data_by_params(queryset, filters):
    conditional_operators = {
        'lt': 'lt',
        'lte': 'lte',
        'gt': 'gt',
        'gte': 'gte',
        'sw': 'istartswith',
        'ew': 'iendswith',
        'et': 'exact',
        'cn': 'icontains',
    }
    if filters:
        dept_ids = filters.get('deptid',[])
        dept_code = list(DeptMaster.objects.filter(dept_id__in = dept_ids).values_list('dept_code'))
        ccr_ids = filters.get('ccrid',[])
        ccr_names = list(CCRMaster.objects.filter(ccr_id__in = ccr_ids).values_list('ccr_name'))
        prod_buff_query = filters.get('pbsz',{})
        proc_buff_query = filters.get('pcbsz',{})
        orders_based_on_buffers = set()
        order_buffer_data = OrderBufferMapping.objects.values('order','buffer','buffer__buffer_size','buffer__buffer_type__buffer_type')
        if prod_buff_query:
            prod_buff_op = conditional_operators.get(prod_buff_query.get('op',None),None)
            prod_val = prod_buff_query.get('val',None)
            if prod_buff_op:
                orders_based_on_buffers.add(
                    data['order'] 
                    for data in order_buffer_data.filter(**{f'buffer__buffer_size__{prod_buff_op}': prod_val})
                )
        if proc_buff_query:
            proc_buff_op = conditional_operators.get(proc_buff_query.get('op',None),None)
            proc_val = proc_buff_query.get('val',None)
            if proc_buff_op:
                orders_based_on_buffers.add(data['order'] for data in order_buffer_data.filter(**{f'buffer__buffer_size__{proc_buff_op}': proc_val}))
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
        return filter_data_by_params(queryset, order_filters, conditional_operators)
    else:
        queryset


def distribute_month_in_weeks(year, month):
    # Get the first and last day of the month
    first_day_of_month = datetime(year, month, 1)
    last_day_of_month = datetime(year, month, calendar.monthrange(year, month)[1])
                
    # Initialize the list to hold weeks
    weeks = []
    current_week = []
                
    # Iterate through each day of the month
    current_day = first_day_of_month
    while current_day <= last_day_of_month:
        current_week.append(current_day)
        # If it's the end of the week or the last day of the month, add the week to weeks list
        if current_day.weekday() == 6 or current_day == last_day_of_month:
            weeks.append(current_week)
            current_week = []
            # Move to the next day
        current_day += timedelta(days=1)
                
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
    order_pending_qty = pending_qty
    extend_of_delay = order_close_date - order_due_date
    tag = 0
    # calculate tag value
    if extend_of_delay != 0 and order_pending_qty > 0:
        tag = OTIFTags.OT_False_IF_False
    elif extend_of_delay == 0 and order_pending_qty == 0:
        tag = OTIFTags.OT_True_IF_True
    elif extend_of_delay == 0 and order_pending_qty > 0:
        tag = OTIFTags.OT_True_IF_False
    elif extend_of_delay != 0 and order_pending_qty == 0:
        tag = OTIFTags.OT_False_IF_True
    else:
        tag = 0
    return tag

def get_past_month_dates(todays_date, months_back):
        first_day_current_month = todays_date.replace(day=1)
        # Calculate the first day of the target month
        target_month = first_day_current_month - timedelta(days=1)
        for _ in range(months_back - 1):
            target_month = target_month.replace(day=1) - timedelta(days=1)
                # Calculate the first and last day of the target month
        first_day_target_month = target_month.replace(day=1)
        last_day_target_month = target_month.replace(day=calendar.monthrange(target_month.year, target_month.month)[1])
        return first_day_target_month, last_day_target_month

    
def get_item_batchsize(item_codes):
    batch_size_map = {}
    if item_codes:
        filter_condition = {'item_code__in' : item_codes}
    else:
        filter_condition= {}
    batchsize_itemcode_map = MasterItemProductionBatchsize.objects.filter(**filter_condition).values('item_code','batch_size')
    logger.info('batch size has been fetched successfully')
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

