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


def filter_order_data_by_params(queryset,filters):
    conitional_operators = {
        'lt' : 'lt',
        'lte' : 'lte',
        'gt' : 'gt',
        'gte' : 'gte',
        'sw' : 'istartswith',
        'ew' : 'iendswith',
        }
    order_data = filters.get('Orders',{})
    if order_data:
        order_ids = order_data.get('oids',[])
        line_ids = order_data.get('lids',[])
        ccr_ids = order_data.get('ccrs',[])
        cust_codes = order_data.get('custC',[])
        cust_names = order_data.get('custN',[])
        plant_names = order_data.get('pls',[])
        ccr_groups = order_data.get('ccrg',[])
        order_types = order_data.get("ot",[])
        if order_ids:
            queryset = queryset.filter(order_id__in = order_ids)
        if line_ids:
            queryset = queryset.filter(line_id__in = line_ids)
        if ccr_ids:
            queryset = queryset.filter(ccr__ccr_id = ccr_ids)
        if cust_codes:
            queryset = queryset.filter(customer__cust_code__in = cust_codes)
        if cust_names:
            queryset = queryset.filter(customer__cust_name__in = cust_names)
        if plant_names:
            queryset = queryset.filter(plant__plant_name__in = plant_names)
    return queryset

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