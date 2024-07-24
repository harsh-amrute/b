from django.shortcuts import render
from rest_framework.views import APIView
from rest_framework import status
from mto_app.common.commonfunctions import CustomPagination, api_response
from drf_yasg.utils import swagger_auto_schema
from drf_yasg import openapi
from django.db.models import F
from mto_app.models import BMReportRemarks, OrderData,POOGIMajorReason,POOGIMinorReason
from .models import *
import logging
from datetime import date
# Create your views here.


logger = logging.getLogger(__name__)



class GetDelayedOrdersForPoogiReasonAssignmentView(APIView):
    pagination = CustomPagination
    @swagger_auto_schema(
        operation_description='Get delayed orders for POOGI reason assignment',
        manual_parameters=[
            openapi.Parameter('isAssigned', openapi.IN_QUERY,type=openapi.TYPE_INTEGER,description='get orders based on POOGI reason assigned or not',required=True),
        ],
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )
    def get(self,request):
        try:
            isAssigned = request.GET.get('isAssigned')
            if not bool(int(isAssigned)):
                filter_condition = {'major_reason__isnull': True}
            else:
                filter_condition = {} 
            colors_of_orders = ['Black','Red']
            order_data  = OrderData.objects.filter(**filter_condition,color__in = colors_of_orders).values('order_id','line_id','order_key','item',
            'item__item_code','plant','plant__plant_name','due_date','planned_release_date','actual_released_date','bpp','total_qty','customer__cust_name','customer__cust_code','major_reason','minor_reason')
            logger.info('Fetched the data for the delayed orders')

            result = []
            for data in order_data:
                combined_data = {
                    'oid': data['order_id'],
                    'lid': data['line_id'],
                    'ok': data['order_key'],
                    'it': data['item'],
                    'ic': data['item__item_code'],
                    'pid': data['plant'],
                    'pln': data['plant__plant_name'],
                    'dd': data['due_date'],
                    'prd': data['planned_release_date'],
                    'bpp': data['bpp'],
                    'os' : "Open",
                    'afg' : 0,
                    'ed' : 0,
                    'rdd' :  (data['actual_released_date'] - data['planned_release_date']).days if data['actual_released_date'] and data['planned_release_date'] else 0,
                    'qdd' : (date.today() - data['due_date']).days if (date.today() - data['due_date']).days>0 and data['due_date'] else 0,
                    'tq': data['total_qty'],
                    'cn': data['customer__cust_name'],
                    'cc': data['customer__cust_code'],
                    'maj': data['major_reason'],
                    'min': data['minor_reason'],
                    'r' : []
                }
                result.append(combined_data)
            paginator = CustomPagination()
            paginated_response_data = paginator.paginate_queryset(result, request)
            return paginator.get_paginated_response(paginated_response_data,msg='Data fetched Successfully',status_code=status.HTTP_200_OK)
        except Exception as ex:
            logger.info(f'An Exception has occured in the poogi delayed orders view due to : {str(ex)}')
            return api_response(msg=f'An Exception has occured in the poogi delayed orders view due to : {str(ex)}',status_code=status.HTTP_400_BAD_REQUEST)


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
            order_remarks_data = BMReportRemarks.objects.filter(order = order_key).values('dept','remark','added_on','added_by')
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
                response[data['plant']][data['major_reason_id']]['minors'].append({
                    'minid' : data['poogi_minor_reason_poogi_major_reason__minor_reason_id'],
                    'minc' : data['poogi_minor_reason_poogi_major_reason__minor_reason_code'],
                    'mind' : data['poogi_minor_reason_poogi_major_reason__minor_reason_desc']
                })
            return api_response(data=response,msg="Poogi reason data has been fetched successfully",status_code=status.HTTP_200_OK)
        except Exception as ex:
            logger.info(f'An exception has ouccured in get poogi reasons api due to {str(ex)}')
            return api_response(msg=f'An exception has ouccured in get poogi reasons api due to {str(ex)}',status_code=status.HTTP_400_BAD_REQUEST)