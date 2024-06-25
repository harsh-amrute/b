from mto_app.models import CCRMaster, FOL_Data, CCRItemTypeMapping, BufferItemTypeMapping
import logging
from drf_yasg.utils import swagger_auto_schema
from rest_framework.views import APIView
from rest_framework import status
from drf_yasg import openapi
from mto_app.common.commonfunctions import api_response , CustomPagination

# Create your views here.

logger = logging.getLogger(__name__)

class EnquiryResponseView(APIView):
    pagination_class = CustomPagination

    @swagger_auto_schema(
        operation_description="Get data for Enquiry Response Screen",
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No data Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )

    def get(self, request):
        try:
            # Fetch ccr master data , ccr group name, plant name and dept name
            ccr_data =  CCRMaster.objects.all().prefetch_related('ccr_group').prefetch_related('plant').prefetch_related('dept').values('ccr_id','ccr_code','ccr_name','ccr_group_id','ccr_group__ccr_group_name','plant_id','dept_id','plant__plant_name','dept__dept_name')
            ccr_ids = [ccr['ccr_id'] for ccr in ccr_data]
            logger.info("Fetched CCR master data")
            

            # Fetch Item Type (Product Group) for all CCRs
            ccr_item_types = CCRItemTypeMapping.objects.filter(ccr_id__in=ccr_ids).values('ccr_id','item_type')
            item_type_list = [item['item_type'] for item in ccr_item_types]
            logger.info("Fetched Item Types for all CCRs")

            # Fetch Item Type (Product Group) and buffer mapping data
            item_types_buffer = BufferItemTypeMapping.objects.filter(item_type__in=item_type_list).prefetch_related('prod_buff').prefetch_related('proc_buff').values('item_type','prod_buff__buffer_size','proc_buff__buffer_size')
            buffer_item_type_map = {}
            for itemType in item_types_buffer:
                if itemType['item_type'] not in buffer_item_type_map:
                   buffer_item_type_map[itemType['item_type']] = {
                        'proc_size' : itemType['proc_buff__buffer_size'], 
                        'prod_size' : itemType['prod_buff__buffer_size'], 
                    }
            logger.info("Fetched Item Types- Buffer mapping data")

            # create ccr-item_type-buffer mapping
            ccr_item_type_map = {}
            for data in ccr_item_types:
                if data['ccr_id'] not in ccr_item_type_map:
                    ccr_item_type_map[data['ccr_id']] = {}

                if data['item_type'] not in ccr_item_type_map[data['ccr_id']]:
                    ccr_item_type_map[data['ccr_id']][data['item_type']] = []
                if data['item_type'] in buffer_item_type_map:
                    ccr_item_type_map[data['ccr_id']][data['item_type']].append(buffer_item_type_map[data['item_type']])

            logger.info("Created CCR_ItemType_Buffer mapping")

            # Fetch FOL data for all CCRs   
            fol_data = FOL_Data.objects.filter(ccr_id__in=ccr_ids).values('ccr_id','fol_in_days')
            ccr_fol_map = {fol['ccr_id']: fol['fol_in_days'] for fol in fol_data}
            logger.info("Fetched fol data for all CCRs")            

            #result = {}
            response_data = []
            for ccr in ccr_data:
                ccr_name = ccr['ccr_name']
                ccr_group_name = ccr['ccr_group__ccr_group_name']
                plant_name = ccr['plant__plant_name']
                dept_name = ccr['dept__dept_name']
                fol = ccr_fol_map.get(ccr['ccr_id'])
                item_types = ccr_item_type_map.get(ccr['ccr_id'])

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

            paginator = CustomPagination()
            paginated_response_data = paginator.paginate_queryset(response_data, request)

            logger.info("Returning the paginated response")
            return paginator.get_paginated_response(paginated_response_data, msg="Enquiry response data fetched successfully", status_code=status.HTTP_200_OK)
            
        except Exception as ex:
            logger.error(f"Exception occurred in Enquiry Response : {str(ex)}")
            return api_response(error=f"Object does not exist: {str(ex)}", status_code=status.HTTP_400_BAD_REQUEST)