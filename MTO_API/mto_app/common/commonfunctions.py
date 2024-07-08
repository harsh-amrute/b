from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework import status
import math
from mto_app.models import *
import logging
import re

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