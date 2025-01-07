from django.shortcuts import render
from rest_framework.views import APIView
from rest_framework import status

from .serializers import BufferMasterSerializer, CCRMasterSerializer, DeptMasterSerializer, OrderTypeMasterSerializer, PlantHolidayListSerializer, UIReportConfigurationsSerializer, PlantMasterSerializer,UserwiseUIReportConfigurationsSerializer
from .common.commonfunctions import CustomPagination, api_response, filter_data_by_params, get_order_data, ePageName
from drf_yasg.utils import swagger_auto_schema
from drf_yasg import openapi
from django.db.models import F, Max
from django.db import transaction
from .models import *
import logging
from datetime import datetime
from enum import Enum
import json
import os
from django.http import FileResponse
from rest_framework.response import Response
from mto_app.utils import AttributeTypes

logger = logging.getLogger(__name__)


# Get API to fetch report configuration based on report name
class UIReportConfigurationsView(APIView):

    @swagger_auto_schema(
        operation_description="Get report configurations by report name",
        responses={
            200: UIReportConfigurationsSerializer(many=True),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        },
        manual_parameters=[
            openapi.Parameter(
                'report_name',
                openapi.IN_QUERY,
                description="Name of the report",
                type=openapi.TYPE_STRING,
            ),
            openapi.Parameter(
                'group',
                openapi.IN_QUERY,
                description="Group parameter",
                type=openapi.TYPE_INTEGER,
            ),
        ],
    )
    def get_column_details(self, col_details):
        return {
            "cc": col_details['col_code'],
            "cp": col_details['col_position'],
            "hd": col_details['header'],
            "v": col_details['visible'],
            "cla": col_details['cell_alignment'],
            "scc": col_details['short_col_code']
        }

    def get(self, request):
        try:
            report_name = request.GET.get('report_name')
            is_group = request.GET.get('group')

            if not report_name:
                return api_response(msg="Report name is required", status_code=status.HTTP_400_BAD_REQUEST)

            is_group_param = bool(int(is_group)) if is_group else False

            # Fetch report configuration based on report name
            report_config = UIReportConfigurations.objects.filter(report_name = report_name).values('col_code',
                'col_position', 'header', 'visible', 'cell_alignment', 'short_col_code', 'header_grouping_id',
                'header_grouping__header_name').order_by('col_position')
            logger.info("Fetched report configuration from ui report configurations successfully")
            if not report_config:
                return api_response(msg="No records found", status_code=status.HTTP_404_NOT_FOUND)

            report_config_map = {data['col_code']: data for data in report_config}

            if is_group_param:
                result = {}
                for data in report_config:   
                    header_name = None
                    if data['header_grouping_id']:
                        header_name = data['header_grouping__header_name']
                    if header_name not in result and header_name is not None:
                        result[header_name] = {
                            "cc": header_name,
                            "ch": [], 
                        }
                    col_details =  None
                    if data['header_grouping_id']:
                        col_details = report_config_map.get(data['col_code'])
                        if col_details:
                            result[header_name]['ch'].append(self.get_column_details(col_details))

                grouped_attributes = list(result.values())
                return api_response(data=grouped_attributes, msg="Report Configuration fetched successfully", status_code=status.HTTP_200_OK)
            else:
                # Return simple report config if group param is False
                result = [self.get_column_details(item) for item in report_config]
                return api_response(data=result, msg="Report Configuration fetched successfully", status_code=status.HTTP_200_OK)
            
        except Exception as e:
            return api_response(error=str(e), status_code=status.HTTP_400_BAD_REQUEST)


class CCRMasterView(APIView):
    @swagger_auto_schema(
        operation_description="Get records from CCRMaster table",
        responses={
            200: CCRMasterSerializer(many=True),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )

    def get(self, request):
        try:
            ccr_data = CCRMaster.objects.filter(is_valid = True).all()
            serializer = CCRMasterSerializer(ccr_data, many=True)
            if serializer.data:
                logger.info("Fetched CCR data from CCRMaster")
                return api_response(data=serializer.data, msg="CCRMaster data fetched successfully", status_code=status.HTTP_200_OK)
            else:
                return api_response(msg="No records found", status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f"Exception occurred at CCRMasterView: {str(e)}")
            return api_response(error=str(e), status_code=status.HTTP_400_BAD_REQUEST)


class PlantMasterView(APIView):

    @swagger_auto_schema(
        operation_description="Get records from PlantMaster table",
        responses={
            200: PlantMasterSerializer(many=True),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )

    def get(self, request):
        try:
            plant_data = PlantMaster.objects.filter(is_valid = True).all()
            serializer = PlantMasterSerializer(plant_data, many=True)
            if serializer.data:
                logger.info("Fetched Plant data from PlantMaster")
                return api_response(data=serializer.data, msg="PlantMaster data fetched successfully", status_code=status.HTTP_200_OK)
            else:
                return api_response(msg="No records found", status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f"Exception occurred at PlantMasterView: {str(e)}")
            return api_response(error=str(e), status_code=status.HTTP_400_BAD_REQUEST)


class BufferMasterView(APIView):

    @swagger_auto_schema(
        operation_description="Get records from BufferMaster table",
        responses={
            200: BufferMasterSerializer(many=True),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )

    def get(self, request):
        try:
            buffer_data = BufferMaster.objects.filter(is_valid = True).all()
            serializer = BufferMasterSerializer(buffer_data, many=True)
            if serializer.data:
                logger.info("Fetched buffer data from BufferMaster")
                return api_response(data=serializer.data, msg="BufferMaster data fetched successfully", status_code=status.HTTP_200_OK)
            else:
                return api_response(msg="No records found", status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f"Exception occurred BufferMasterView: {str(e)}")
            return api_response(error=str(e), status_code=status.HTTP_400_BAD_REQUEST)


class PlantHolidayListView(APIView):

    @swagger_auto_schema(
        operation_description="Get records from PlantHolidayList table",
        responses={
            200: PlantHolidayListSerializer(many=True),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )

    def get(self, request):
        try:
            plant_holiday_list_data = PlantHolidayList.objects.all()
            serializer = PlantHolidayListSerializer(plant_holiday_list_data, many=True)
            if serializer.data:
                logger.info("Fetched Plant Holiday data from PlantHolidayList")
                return api_response(data=serializer.data, msg="PlantHolidayList data fetched successfully", status_code=status.HTTP_200_OK)
            else:
                return api_response(msg="No records found", status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f"Exception occurred at PlantHolidayListView: {str(e)}")
            return api_response(error=str(e), status_code=status.HTTP_400_BAD_REQUEST)

class POOGIMajorMinorReasonView(APIView):

    @swagger_auto_schema(
        operation_description="Get records from POOGIMajorReason table",
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        },
        manual_parameters=[
            openapi.Parameter(
                'userName',
                openapi.IN_QUERY,
                description="userName of logged in user",
                type=openapi.TYPE_STRING,
            ),
        ],
    )

    def get(self, request, format=None):
        try:
            user_name = request.GET.get('userName')
            logger.info(f"Received GET request with userName: {user_name}")
            if not user_name:
                logger.error("userName parameter is required")
                return api_response(error="userName parameter is required", status_code=status.HTTP_400_BAD_REQUEST)

            plant_ids = UserPlantDeptMapping.objects.filter(user_name = user_name).values_list('plant', flat=True)
            poogi_major_reasons = POOGIMajorReason.objects.filter(plant__in = plant_ids).prefetch_related('poogi_minor_reason_poogi_major_reason').prefetch_related('plant').values('major_reason_id', 'major_reason_code'
                , 'major_reason_desc', 'plant__plant_name', 'poogi_minor_reason_poogi_major_reason__minor_reason_id', 'poogi_minor_reason_poogi_major_reason__minor_reason_code', 'poogi_minor_reason_poogi_major_reason__minor_reason_desc')
            all_major_minor_reasons = {}
            for data in poogi_major_reasons:
                mjr_id = data["major_reason_id"]

                if mjr_id not in all_major_minor_reasons:
                    all_major_minor_reasons[mjr_id] = {
                        'mjr_id': data['major_reason_id'],
                        'mjr_code': data['major_reason_code'],
                        'mjr_desc': data['major_reason_desc'],
                        'plant_name': data['plant__plant_name'],
                        'min_r': []
                    }
                all_major_minor_reasons[mjr_id]['min_r'].append(
                    {
                        "id" : data['poogi_minor_reason_poogi_major_reason__minor_reason_id'],
                        "code" : data['poogi_minor_reason_poogi_major_reason__minor_reason_code'],
                        "desc" : data['poogi_minor_reason_poogi_major_reason__minor_reason_desc']    
                    }
                )
            response_data = list(all_major_minor_reasons.values())
            if all_major_minor_reasons:
                logger.info("Fetched Major and minor reasons from POOGIMajorReason and POOGIMinorReason")
                return api_response(data=response_data, msg="POOGI Major and Minor Reasons data fetched successfully", status_code=status.HTTP_200_OK)
            else:
                return api_response(msg="No records found", status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f"Exception occurred at POOGIMajorMinorReasonView: {str(e)}")
            return api_response(error=str(e), status_code=status.HTTP_400_BAD_REQUEST)


class DeptMasterView(APIView):

    @swagger_auto_schema(
        operation_description="Get records from DeptMaster table",
        responses={
            200: DeptMasterSerializer(many=True),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )

    def get(self, request):
        try:
            dept_data = DeptMaster.objects.filter(is_valid = True).all()
            serializer = DeptMasterSerializer(dept_data, many=True)
            if serializer.data:
                logger.info("Fetched buffer data from DeptMaster")
                return api_response(data=serializer.data, msg="DeptMaster data fetched successfully", status_code=status.HTTP_200_OK)
            else:
                return api_response(msg="No records found", status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f"Exception occurred at DeptMasterView: {str(e)}")
            return api_response(error=str(e), status_code=status.HTTP_400_BAD_REQUEST)
        

class OrderTypeMasterView(APIView):

    @swagger_auto_schema(
        operation_description="Get records from Order Type Master table",
        responses={
            200: OrderTypeMasterSerializer(many=True),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )

    def get(self, request):
        try:
            ord_type_data = OrderTypeMaster.objects.all()
            serializer = OrderTypeMasterSerializer(ord_type_data, many=True)
            if serializer.data:
                logger.info("Fetched Order type data from Order Type Master")
                return api_response(data=serializer.data, msg="Order Type Master data fetched successfully", status_code=status.HTTP_200_OK)
            else:
                return api_response(msg="No records found", status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f"Exception occurred at OrderTypeMasterView: {str(e)}")
            return api_response(error=str(e), status_code=status.HTTP_400_BAD_REQUEST)


class RunDateTimeView(APIView):

    @swagger_auto_schema(
        operation_description="Get records from RunDateTime table",
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )

    def get(self, request):
        try:
            date = RunDateTime.objects.latest('run_date_success')
            response_data = None

            if date.run_date_success:
                run_date = date.run_date_success.date() # get only date and remove time stamp
                response_data = str(run_date)

            if response_data:
                logger.info("Fetched run date from RunDateTime")
                return api_response(data=response_data, msg="RunDateTime data fetched successfully", status_code=status.HTTP_200_OK)
            else:
                return api_response(msg="No records found", status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f"Exception occurred at RunDateTimeView: {str(e)}")
            return api_response(error=str(e), status_code=status.HTTP_400_BAD_REQUEST)

class UserwiseUIReportConfigurationView(APIView):

    @swagger_auto_schema(
        operation_description="Get records from UserwiseUiReportConfiguration table",
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        },
        manual_parameters=[
            openapi.Parameter('userName', openapi.IN_QUERY, description="logged in user name", type=openapi.TYPE_STRING),
            openapi.Parameter('reportNameId', openapi.IN_QUERY, description="report for which logged in user have saved the settings", type=openapi.TYPE_STRING)
        ],
    )

    def get(self, request):
        try:
            user_name = request.GET.get('userName')
            report_name_id = request.GET.get('reportNameId')
            response_data = UserwiseUIReportConfigurations.objects.filter(report_name_id = report_name_id, user_name = user_name).values('columns_settings')
            if response_data:
                logger.info("Fetched userwise UI report configuration data from User wise UI Report configuration")
                return api_response(data=response_data, msg="User wise UI Report configuration data fetched successfully", status_code=status.HTTP_200_OK)
            else:
                return api_response(msg="No records found", status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f"Exception occurred at UserwiseUiReportConfiguration: {str(e)}")
            return api_response(error=str(e), status_code=status.HTTP_400_BAD_REQUEST)

class UpdateUserwiseUIReportConfigurationView(APIView):
    serializer_class = UserwiseUIReportConfigurationsSerializer

    @swagger_auto_schema(
        operation_description="Get records from UserwiseUiReportConfiguration table",
        responses={
            200: openapi.Response(description="Successful response"),
            400: openapi.Response(description="Bad Request"),
        },
        request_body=openapi.Schema(
            type=openapi.TYPE_ARRAY,
            items=openapi.Schema(
                type=openapi.TYPE_OBJECT,
                properties={
                    'un': openapi.Schema(type=openapi.TYPE_STRING, description='User name'),
                    'rn_id': openapi.Schema(type=openapi.TYPE_STRING, description='Report name id'),
                    'cs': openapi.Schema(type=openapi.TYPE_STRING, description='columns settings')
                },
                required=['un', 'rn_id', 'cs']
            )
        ),
    )

    def put(self, request, *args, **kwargs):
        try:
            serializer = self.serializer_class(data=request.data, many=True)
            serializer.is_valid(raise_exception=True)
            data = serializer.validated_data
            user_name = ''
            report_name_id = ''
            column_setting = ''
            for item in data:
                user_name = item['un']
                report_name_id = item['rn_id']
                column_setting=item['cs']
            existing_record = UserwiseUIReportConfigurations.objects.filter(user_name = user_name, report_name_id = report_name_id)
            if existing_record:
                UserwiseUIReportConfigurations.objects.filter(user_name = user_name, report_name_id = report_name_id).update(columns_settings = column_setting)
            else:
                UserwiseUIReportConfigurations.objects.create(user_name = user_name, report_name_id = report_name_id, columns_settings = column_setting, updated_on = datetime.now())
            logger.info('All records updated successfully')
            return api_response(msg='All records updated successfully', status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f'Error occurred at Update userwise UI report configuration: {e}')
            return api_response(msg=f'Error occurred: {e}', status_code=status.HTTP_400_BAD_REQUEST)


class CCRGroupMasterView(APIView):
    @swagger_auto_schema(
        operation_description="Get records from CCRGroupMaster",
        manual_parameters=[
                openapi.Parameter('wh',openapi.IN_QUERY,type=openapi.TYPE_INTEGER,description='parameter for requirement of working hour')
        ],
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )
    def get(self,request):
        try:
            working_hours_params = request.GET.get('wh')
            isWorkingHourrequired = bool(int(working_hours_params)) if working_hours_params is not None else False
            ccr_group_data = CCRGroupMaster.objects.filter(is_valid = True).all().prefetch_related('Master_CCRGroup')
            ccr_group_master_dict = {}
            for data in ccr_group_data:
                if data.ccr_group_name not in ccr_group_master_dict:
                    ccr_group_master_dict[data.ccr_group_name] = {
                        'ccr_group_code' : data.ccr_group_code,
                        'ccr_group_id' : data.ccr_group_id,
                        'ccrs' : []
                    }
                for ccr in data.Master_CCRGroup.all():
                    if ccr.is_valid == True:
                        ccr_info = {
                            'ccr_id': ccr.ccr_id,
                            'ccr_code': ccr.ccr_code,
                            'ccr_name': ccr.ccr_name,
                            'plant' : ccr.plant.plant_id if ccr.plant is not None else None
                        }
                        if isWorkingHourrequired:
                            ccr_info['whpd'] = ccr.working_hours_per_day
                    
                        ccr_group_master_dict[data.ccr_group_name]['ccrs'].append(ccr_info)

            return api_response(data = ccr_group_master_dict,msg="All the ccr group master data has been fetched", status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f"Exception occurred in CCRGroupMasterView: {str(e)}")
            return api_response(error=str(e), status_code=status.HTTP_400_BAD_REQUEST)

class MarketOperatingLeadTimeMasterView(APIView):
    @swagger_auto_schema(
        operation_description="Get records from Market Operating Lead Time Master",
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )
    def get(self,request):
        try:
            market_lead_time_data = MarketOperatingLeadTimeMaster.objects.values('item_type','item_type__item_type','market_based_order_type','lead_time')
            result = []
            for data in market_lead_time_data:
                combined_data = {
                    'itid' : data['item_type'],
                    'it' : data['item_type__item_type'],
                    'mbot' : data['market_based_order_type'],
                    'lt' : data['lead_time'] 
                }
                result.append(combined_data)
            return api_response(data=result,msg='Master data for market operating lead time has been fetched',status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f"Exception occurred at MarketOperatingLeadTimeMasterView: {str(e)}")
            return api_response(error=str(e), status_code=status.HTTP_400_BAD_REQUEST)

class CCRItemTypeMapView(APIView):

    @swagger_auto_schema(
        operation_description="Get records from CCRItemTypeMap table",
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )

    def get(self, request):
        try:
            ccr_item_type_mapping = CCRItemTypeMapping.objects.annotate(ccrId=F('ccr__ccr_id'),it=F('item_type__item_type_id'), tt=F('touch_time_in_mins')).values('ccrId','it','tt')

            if ccr_item_type_mapping:
                logger.info("Fetched CCR - Item Type Mapping")
                return api_response(data=ccr_item_type_mapping, msg="CCR - Item Type Mapping fetched successfully", status_code=status.HTTP_200_OK)
            else:
                return api_response(msg="No CCR - Item Type Mapping found", status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f"Exception occurred in CCRItemTypeMapView: {str(e)}")
            return api_response(error=str(e), status_code=status.HTTP_400_BAD_REQUEST)

class DailyWorkingCalendarView(APIView):

    @swagger_auto_schema(
        operation_description="Get records from Daily Working calendar table",
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )

    def get(self, request):
        try:
            daily_working_calendar = DailyWorkingCalendar.objects.annotate(wd=F('working_date'),ccrId=F('ccr__ccr_id'),PlId=F('plant__plant_id')).values('lno','wd','ccrId','PlId')
            
            if daily_working_calendar:
                logger.info("Fetched Daily Working calendar data")
                return api_response(data=daily_working_calendar, msg="Daily Working calendar fetched successfully", status_code=status.HTTP_200_OK)
            else:
                return api_response(msg="No Daily Working calendar data found", status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f"Exception occurred in DailyWorkingCalendarView: {str(e)}")
            return api_response(error=str(e), status_code=status.HTTP_400_BAD_REQUEST)

class FOLDataView(APIView):

    @swagger_auto_schema(
        operation_description="Get FOL data",
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )

    def get(self, request):
        try:
            fol_data = FOL_Data.objects.annotate(ccrId=F('ccr__ccr_id'),fol_ed=F('fol_end_date'),ocu=F('occupied_qty_in_units'),ocm=F('occupied_qty_in_mins'),fol=F('fol_in_days'),stpl=F('stpl_in_days')).values('ccrId','fol_ed','ocu','ocm','fol','stpl')
            data = {data['ccrId'] : data for data in fol_data}
            if data:
                logger.info("FOL data fetched")
                return api_response(data=data, msg="FOL data fetched successfully", status_code=status.HTTP_200_OK)
            else:
                return api_response(msg="No FOL data found", status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f"Exception occurred in FOLDataView: {str(e)}")
            return api_response(error=str(e), status_code=status.HTTP_400_BAD_REQUEST)

class RouteDetailsView(APIView):
 
    @swagger_auto_schema(
        operation_description="Get route details data",
        manual_parameters=[
            openapi.Parameter('r_id', openapi.IN_QUERY, description="Route Id", type=openapi.TYPE_INTEGER)
        ],
         responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No data Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )
 
    def get(self,request):
        param_route_id = request.GET.get('r_id')
        try:
            if param_route_id is not None:
                route_details = RouteDetails.objects.filter(route_id = param_route_id).annotate(ccrId=F('ccr'),routeId=F('route'),ccrGrpId=F('ccr_grp'),ps=F('position')).values('routeId','ccrId','ccrGrpId','ps')
            else:
                route_details = RouteDetails.objects.annotate(ccrId=F('ccr'),routeId=F('route'),ccrGrpId=F('ccr_grp'),ps=F('position')).values('routeId','ccrId','ccrGrpId','ps')
            if route_details:
                logger.info("Route details fetched")
                return api_response(data=route_details, msg="Route details fetched successfully", status_code=status.HTTP_200_OK)
            else:
                return api_response(msg="No Route details found", status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.info(f'An Exception has occurred while fetching Route details {str(e)}')
            return api_response(msg=f'An Exception has occurred while fetching Route details because of {str(e)}',status_code=status.HTTP_400_BAD_REQUEST)

class SystemTypeEnum(Enum):
    MTO = "MTO"
    MTA = "MTA"

def is_request_input_valid(page_name, release_date, all_orders, is_assigned, color, start_range, end_range, rm_horizon, sup_horizon):
    result = api_response(status_code=status.HTTP_200_OK)

    if page_name is None:
        logger.error("Page name parameter is required")
        result = api_response(error="Page name paramter is required", status_code=status.HTTP_400_BAD_REQUEST)

    # Check for "Proc_Material_Requirement" and release_date
    if page_name == ePageName.PROC_MATERIAL_REQUIREMENT.value and not release_date:
        result =  api_response(error="release_date is a required parameter", status_code=status.HTTP_400_BAD_REQUEST)

    # Check for "Proc_Procurement_Planning" and release_date
    if page_name == ePageName.PROC_PROCUREMENT_PLANNING.value and not release_date:
        result = api_response(error="release_date is a required parameter", status_code=status.HTTP_400_BAD_REQUEST)
    
    # Check for "Prod_Dynamic_Release_Management" and ao
    if page_name == ePageName.PROD_DYNAMIC_RELEASE_MANAGEMENT.value and not all_orders:
        result = api_response(error="ao is a required parameter", status_code=status.HTTP_400_BAD_REQUEST)
    
    # Check for "Poogi_Reason_For_Delayed_Orders" and ao
    if page_name == ePageName.POOGI_REASON_FOR_DELAYED_ORDERS.value and not is_assigned:
        result = api_response(error="isAssigned is a required parameter", status_code=status.HTTP_400_BAD_REQUEST)
    
    # Check for "Material_Coverage_for_Open_Sales_Order" and ensure Color, S, E are provided
    if page_name == ePageName.MATERIAL_COVERAGE_FOR_OPEN_SO.value:
        if not color or not start_range or not end_range:
            result = api_response(
                error="Color, S, and E are required parameters for Material_Coverage_for_Open_Sales_Order",
                status_code=status.HTTP_400_BAD_REQUEST
            )
        
    # Check for "Proc_Expediting_RM_And_Suppliers" and ensure rm_horizon or sup_horizon is provided
    if page_name == ePageName.PROC_EXPEDITING_RM_AND_SUPPLIERS.value:
        if not rm_horizon and not sup_horizon:
            result = api_response(
                error="Either rm_horizon or sup_horizon is required for Material_Coverage_for_Open_Sales_Order",
                status_code=status.HTTP_400_BAD_REQUEST
            )
        
    maxAllowedHorizon = 90
    if page_name == ePageName.PROC_EXPEDITING_RM_AND_SUPPLIERS.value:
        if rm_horizon:
            if int(rm_horizon) > maxAllowedHorizon:
                result = api_response(msg="Data beyond 90 days cannot be shown", status_code=status.HTTP_400_BAD_REQUEST)
        if sup_horizon:
            if int(sup_horizon) > maxAllowedHorizon:
                result = api_response(msg="Data beyond 90 days cannot be shown", status_code=status.HTTP_400_BAD_REQUEST)
    
    return result

class GetFilterDataView(APIView):
    
    @swagger_auto_schema(
        manual_parameters=[
            openapi.Parameter(
                'page_name',
                openapi.IN_QUERY,
                description="Pass page type to know for which API filter needs to be applied",
                type=openapi.TYPE_STRING,
                required=True,
            ),
            openapi.Parameter(
                'release_date',
                openapi.IN_QUERY,
                description="Optional release date to filter the data",
                type=openapi.TYPE_STRING,
                required=False,
            ),
            openapi.Parameter(
                'Color',
                openapi.IN_QUERY,
                description="Colors to filter orders",
                type=openapi.TYPE_STRING,
                required=False,
            ),
            openapi.Parameter(
                'S',
                openapi.IN_QUERY,
                description="Start range for due date",
                type=openapi.TYPE_INTEGER,
                required=False,
            ),
            openapi.Parameter(
                'E',
                openapi.IN_QUERY,
                description="End range for due date",
                type=openapi.TYPE_INTEGER,
                required=False,
            ),
            openapi.Parameter(
                'FromDate',
                openapi.IN_QUERY,
                description="from which date data need to be collected",
                type=openapi.TYPE_STRING,
                required=False,
            ),
            openapi.Parameter(
                'ToDate',
                openapi.IN_QUERY,
                description="to which date data need to be collected, this will be the last date of current month",
                type=openapi.TYPE_STRING,
                required=False,
            ),
            openapi.Parameter(
                'ao',
                openapi.IN_QUERY,
                description="parameter for all orders",
                type=openapi.TYPE_INTEGER,
                required=False,
            ),
            openapi.Parameter(
                'rm_horizon',
                openapi.IN_QUERY,
                description="RM Horizon",
                type=openapi.TYPE_INTEGER,
                required=False,
            ),
            openapi.Parameter(
                'supplier_horizon',
                openapi.IN_QUERY,
                description="Supplier Horizon",
                type=openapi.TYPE_INTEGER,
                required=False,
            ),
            openapi.Parameter(
                'isAssigned',
                openapi.IN_QUERY,
                description="Get orders based on POOGI reason assigned or not",
                type=openapi.TYPE_INTEGER,
                required=False,
            ),
        ],
        responses={200: 'Success', 404: 'Not Found'}
    )

    def get(self, request, format=None):
        try:
            page_name = request.GET.get('page_name')
            release_date = request.GET.get('release_date')
            all_orders = request.GET.get('ao')
            color = request.GET.get('Color')
            start_range = request.GET.get('S')
            end_range = request.GET.get('E')
            rm_horizon = request.GET.get('rm_horizon')
            sup_horizon = request.GET.get('supplier_horizon')
            is_assigned = request.GET.get('isAssigned')

            # function to check request input is valid or not
            result = is_request_input_valid(page_name,release_date, all_orders, is_assigned, color, start_range, end_range, rm_horizon, sup_horizon)
            if result.status_code != status.HTTP_200_OK:
                return result
            
            #function to filter out order data based on page name
            order_data = get_order_data(page_name, request, release_date=release_date)
            logger.info("Fetched order data from MTOOrderData")

            order_info_map = {(order['order_id'], order['line_id']): {'order_value': order['order_value'],'cust_code': order['customer'],'major_reason': order['major_reason'], 'minor_reason': order['minor_reason'],'dept': order['dept'], 'vf_order_type': order['vf_order_type'], 'order_type': order['order_type']} for order in order_data}
            line_attributes_map = {(line['order_id'], line['line_id']): line['line_order_attributes'] for line in order_data}

            # Fetch item descriptions from ItemMaster based on item codes from orders
            all_item_codes = set(order['item'] for order in order_data)
            sku_descriptions = {sku['item_code']: sku['item_description'] for sku in ItemMaster.objects.filter(item_code__in=all_item_codes).values('item_code', 'item_description')}
            logger.info("Fetched SKU descriptions from ItemMaster")

            # Get unique plant_ids from mto_data
            if page_name == ePageName.PROC_DAY_WISE_COVERAGE.value or page_name == ePageName.POOGI_REASON_FOR_DELAYED_ORDERS.value:
                plant_ids= set(order['plant'] for order in order_data)
            else:
                plant_ids = order_data.values_list('plant', flat=True).distinct()
            
            # Fetch plant_name from PlantMaster based on plant_ids
            plant_data = PlantMaster.objects.filter(plant_id__in=plant_ids).values('plant_id', 'plant_name')
            logger.info("Fetched plant name from PlantMaster")
            plant_info_map = {plant['plant_id']: plant['plant_name'] for plant in plant_data}

            # Fetch buffer information from OrderBufferMapping and BufferMaster
            if page_name == ePageName.PROC_DAY_WISE_COVERAGE.value or page_name == ePageName.POOGI_REASON_FOR_DELAYED_ORDERS.value:
                order_keys = set(order['order_key'] for order in order_data)
            else:
                order_keys = order_data.values_list('order_key', flat=True).distinct()
            buffer_mappings = OrderBufferMapping.objects.filter(order__order_key__in=order_keys).values('order__order_id', 'order__line_id', 'buffer_id')
            buffer_ids = set(mapping['buffer_id'] for mapping in buffer_mappings)
            buffer_data = BufferMaster.objects.filter(buffer_id__in=buffer_ids).values('buffer_id', 'buffer_size', 'buffer_type__buffer_type')

            buffer_info_map = {(mapping['order__order_id'], mapping['order__line_id']): {'pbsz': None, 'pcbsz': None} for mapping in buffer_mappings}

            for buffer in buffer_data:
                buffer_type = buffer['buffer_type__buffer_type']
                for mapping in buffer_mappings:
                    if mapping['buffer_id'] == buffer['buffer_id']:
                        if buffer_type == 'Production':
                            buffer_info_map[(mapping['order__order_id'], mapping['order__line_id'])]['pbsz'] = buffer['buffer_size']
                        elif buffer_type == 'Procurement':
                            buffer_info_map[(mapping['order__order_id'], mapping['order__line_id'])]['pcbsz'] = buffer['buffer_size']

            logger.info("Fetched buffer related information from OrderBufferMapping and BufferMaster")

            #Get unique route_ids from order_data
            if page_name == ePageName.PROC_DAY_WISE_COVERAGE.value or page_name == ePageName.POOGI_REASON_FOR_DELAYED_ORDERS.value:
                route_ids = set(order['route'] for order in order_data)
            else:
                route_ids = order_data.values_list('route_id', flat=True).distinct()

            # Fetch route, ccr, and ccr_grp details from RouteDetails based on route_ids
            route_details = RouteDetails.objects.filter(route_id__in=route_ids).values('route_id', 'ccr_id', 'ccr_grp_id','ccr__dept_id')
            route_info_map = {}
            for detail in route_details:
                route_id = detail['route_id']
                if route_id not in route_info_map:
                    route_info_map[route_id] = []
                route_info_map[route_id].append({
                    "rid": detail['route_id'],
                    "ccrid": detail['ccr_id'],
                    "grpid": detail['ccr_grp_id'],
                    "deptid": detail['ccr__dept_id']
                })
            logger.info("Fetched route, ccr, and ccr_grp details from RouteDetails based on route_ids")

            #Fetch customer related information
            if page_name == ePageName.PROC_DAY_WISE_COVERAGE.value or page_name == ePageName.POOGI_REASON_FOR_DELAYED_ORDERS.value:
                customer_codes = set(order['customer'] for order in order_data)
            else:
                customer_codes = order_data.values_list('customer', flat=True).distinct()
            customer_data = CustomerMaster.objects.filter(id__in=customer_codes).values('id', 'cust_code', 'cust_name', 'attribute')
            customer_transformed_data = []
            for customer in customer_data:
                customer_info = {
                    "cc": customer['cust_code'],
                    "cn": customer['cust_name']
                }
                if customer['attribute']:
                    customer_info.update(customer['attribute'])      # directly update json value of object
                customer_transformed_data.append(customer_info)

            logger.info("Fetched customer related information")

            order_attributes_data = []
            for orders in order_data:
                order_info = {
                    "id": orders['order_id']
                }
                if orders['order_attributes']:
                    order_info.update(orders['order_attributes'])
                order_attributes_data.append(order_info)

            transformed_data = [
                {
                    "id": item['order_id'],
                    "lid": item['line_id'],
                    "ic": item['item'],
                    "ide": sku_descriptions.get(item['item'], ""),
                    "ov": order_info_map.get((item['order_id'], item['line_id']), {}).get('order_value'),
                    "cc": order_info_map.get((item['order_id'], item['line_id']), {}).get('cust_code'),
                    "ot": order_info_map.get((item['order_id'], item['line_id']), {}).get('order_type'),
                    "pn": plant_info_map.get(item['plant']),
                    "route": item['route'],
                    "pbsz": buffer_info_map.get((item['order_id'], item['line_id']), {}).get('pbsz'),  # Adding production buffer size
                    "pcbsz": buffer_info_map.get((item['order_id'], item['line_id']), {}).get('pcbsz'),  # Adding procurement buffer size
                    "majid": order_info_map.get((item['order_id'], item['line_id']), {}).get('major_reason'),
                    "minid": order_info_map.get((item['order_id'], item['line_id']), {}).get('minor_reason'),
                    "deptid": order_info_map.get((item['order_id'], item['line_id']), {}).get('dept'),
                    "ms": order_info_map.get((item['order_id'], item['line_id']), {}).get('vf_order_type'),
                }
                for item in order_data
            
            ]

            # Adding the line attributes if they exist
            for item in transformed_data:
                line_attributes = line_attributes_map.get((item['id'], item['lid']), {})
                if line_attributes:
                    item.update(line_attributes)

            # Add mappings details to the response data
            mappings = [
                {
                    "rid": detail['route_id'],
                    "ccrid": detail['ccr_id'],
                    "grpid": detail['ccr_grp_id'],
                    "deptid": detail['ccr__dept_id']
                }
                for detail in route_details
            ]
            logger.info("Added mappings detail")

            # Add ccr details to the response data
            ccr_data = CCRMaster.objects.all().values('ccr_id', 'ccr_name')
            ccrs = {
                detail['ccr_id']: {
                    "nm": detail['ccr_name']
                }
                for detail in ccr_data
            }
            logger.info("Added Master CCR details")

            # Add ccr group details to the response data
            ccr_grp_data = CCRGroupMaster.objects.all().values('ccr_group_id', 'ccr_group_name')
            ccrgroups = {
                detail['ccr_group_id']: {
                    "nm": detail['ccr_group_name']
                }
                for detail in ccr_grp_data
            }
            logger.info("Added Master CCR Group details")

            # Add deptartment details to the response data
            dept_data = DeptMaster.objects.all().values('dept_id', 'dept_name')
            dept = {
                detail['dept_id']: {
                    "nm": detail['dept_name']
                }
                for detail in dept_data
            }
            logger.info("Added Department details")

            # Add major reason details to the response data
            major_reason_data = POOGIMajorReason.objects.all().values('major_reason_id','major_reason_code')
            major_reason = {
                detail['major_reason_id']: {
                    "name": detail['major_reason_code'],
                    "min": []
                }
                for detail in major_reason_data
            }
            logger.info("Added major reason details")

            # Add minor details to the related major reason
            minor_reason_data = POOGIMinorReason.objects.all().values('minor_reason_id','minor_reason_code','major_reason_id')
            for detail in minor_reason_data:
                major_reason_id = detail['major_reason_id']
                minor_reason_info = {
                    "id": detail['minor_reason_id'],
                    "name": detail['minor_reason_code']
                }
                if major_reason_id in major_reason:
                    major_reason[major_reason_id]["min"].append(minor_reason_info)

            logger.info("Added minor reason details")

            # Add hdr key data details to the response data
            hdr_key_data = AttributeConfiguration.objects.filter(attribute_type__in=[AttributeTypes.Customer.value, AttributeTypes.Order.value, AttributeTypes.Line.value],is_active = True).values('attribute_name','attribute_type', 'short_name', 'filter_sequence','is_number')
            cattr = []
            oattr = []
            lattr = []

            for attribute in hdr_key_data:
                attr_info = {"key": attribute['short_name'], "name": attribute['attribute_name'], "filter_sequence": attribute['filter_sequence'],'is_number': attribute['is_number']}
                if attribute['attribute_type'] == "customer":
                    cattr.append(attr_info)
                elif attribute['attribute_type'] == "order":
                    oattr.append(attr_info)
                elif attribute['attribute_type'] == "line":
                    lattr.append(attr_info)

            # Sort the attributes based on the filter_sequence
            cattr.sort(key=lambda x: x['filter_sequence'])
            oattr.sort(key=lambda x: x['filter_sequence'])
            lattr.sort(key=lambda x: x['filter_sequence'])

            # Remove the filter_sequence key from each attribute after sorting
            for attr_list in [cattr, oattr, lattr]:
                for attr in attr_list:
                    attr.pop('filter_sequence', None)

            hdrkeymap = {
                "cattr": cattr,
                "oattr": oattr,
                "lattr": lattr
            }
            logger.info("Added hdr key map details")

            system_type = DBRSettings.objects.get(flag="SystemType").value
            # Create the enum based on the system type
            if system_type == "2":
                system_type_enum = [SystemTypeEnum.MTO.value, SystemTypeEnum.MTA.value]
            elif system_type == "1":
                system_type_enum = [SystemTypeEnum.MTA.value]
            elif system_type == "0":
                system_type_enum = [SystemTypeEnum.MTO.value]
            else:
                system_type_enum = []

            logger.info("Fetched system type based on DBRSettings model")

            logger.info('All records updated successfully')
            return api_response(msg='All records fetched successfully', data={"customers": customer_transformed_data, "ordLineItems": transformed_data, "ordAttr": order_attributes_data, "mappings": mappings, "ccrs": ccrs, "ccrgroups": ccrgroups, "dept": dept, "mjar": major_reason, "hdrkeymap": hdrkeymap, "system_type": system_type_enum}, status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f"Exception occurred: {str(e)}")
            return api_response(error=f"Object does not exist: {str(e)}", status_code=status.HTTP_400_BAD_REQUEST) 
        
        
class GetDBRSettingsView(APIView):
    @swagger_auto_schema(
        operation_description='Get the DBR settings',
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No data Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )
    def get(self,request):
        try:
            dbr_settings = DBRSettings.objects.values('flag','value')
            data = []
            for settings in dbr_settings:
                combined_data = {
                    'flag' : settings['flag'],
                    'value' : settings['value']
                }
                data.append(combined_data)
            return api_response(data=data,msg='DBR settings has been fetched successfully',status_code=status.HTTP_200_OK)
        except Exception as ex:
            return api_response(msg=f'An exception has occurred in fetching dbr settings due to {str(ex)}',status_code=status.HTTP_400_BAD_REQUEST)

class GetBufferTypeMasterView(APIView):
    @swagger_auto_schema(
        operation_description='Get Buffer type master',
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No data Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )
    def get(self,request):
        try:
            buffer_types = BufferTypeMaster.objects.filter(is_valid=True).values('buffer_type_id','buffer_type','buffer_type_desc')
            response_data = []
            for buffer_type in buffer_types:
                data = {
                    'id' : buffer_type['buffer_type_id'],
                    'nm' : buffer_type['buffer_type'],
                    'dsc' : buffer_type['buffer_type_desc']
                }
                response_data.append(data)

            return api_response(data=response_data,msg='Buffer Type Master has been fetched successfully',status_code=status.HTTP_200_OK)
        except Exception as ex:
            return api_response(msg=f'An exception has occurred in fetching Buffer Type Master due to {str(ex)}',status_code=status.HTTP_400_BAD_REQUEST)

class AddBufferMasterView(APIView):
    @swagger_auto_schema(
        operation_description="Add buffer to buffer master",
        request_body=openapi.Schema(
            type=openapi.TYPE_ARRAY,
            items=openapi.Schema(
                type=openapi.TYPE_OBJECT,
                properties={
                    'tid': openapi.Schema(type=openapi.TYPE_STRING, description='Task Id'),#requesterId_datetime
                    'ti_id': openapi.Schema(type=openapi.TYPE_INTEGER, description='Task Instance Id'), # 1 , 2...
                    'uid': openapi.Schema(type=openapi.TYPE_STRING, description='User Id'),
                    'unm': openapi.Schema(type=openapi.TYPE_STRING, description='User name'),
                    'mmid': openapi.Schema(type=openapi.TYPE_INTEGER, description='Master mapper Id'), # 1 for Buffer Master
                    'buffData':  openapi.Schema(
                        type=openapi.TYPE_ARRAY,
                        items=openapi.Schema(
                            type=openapi.TYPE_OBJECT,
                            properties={
                                'tbmId': openapi.Schema(type=openapi.TYPE_INTEGER, description='Buffer Master Task Id'), #1/2/3/....
                                'bcd': openapi.Schema(type=openapi.TYPE_STRING, description='Buffer Code'),
                                'bd': openapi.Schema(type=openapi.TYPE_STRING, description='Buffer Name'),
                                'bsz': openapi.Schema(type=openapi.TYPE_INTEGER, description='Buffer Size'),
                                'slt': openapi.Schema(type=openapi.TYPE_INTEGER, description='SLT'),
                                'mlt': openapi.Schema(type=openapi.TYPE_INTEGER, description='MLT'),
                                'bt_id': openapi.Schema(type=openapi.TYPE_INTEGER, description='Buffer Type Id'),
                                'ib': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is Blue Buffer'),
                                'ia': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is Approved'),
                                'bid': openapi.Schema(type=openapi.TYPE_INTEGER, description='Buffer Id'),
                                'iv': openapi.Schema(type=openapi.TYPE_BOOLEAN, description="Is Valid"), # Active / Inactive,                                
                                'cm': openapi.Schema(type=openapi.TYPE_STRING, description='Comment if any row is rejected')
                            },
                            required=['bcd', 'bsz','bd','slt','mlt','ib','bt_id','bid','iv','cm']
                        )
                    )
                },
                required=['mid','uid', 'unm','mmid','buffData']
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
            logger.info("Add Buffer to Master Processing started")
            # update task intance   /  task buffer master /  buffer master

            #get current datetime
            date_time = datetime.now()

            # read data sent in parameters
            for data in request.data:
                task_id = data.get('tid')
                task_instance_id = data.get('ti_id')
                user_id = data.get('uid')
                user_name = data.get('unm')
                master_mapper_id = data.get('mmid')
                buffers_to_be_added = data.get('buffData', [])
            logger.info('Read parameters for API')

            task_action_status_instance_Approved = TaskActionStatusMaster.objects.filter(task_status_desc = 'Approved').first() #3
            task_action_status_instance_Rejected = TaskActionStatusMaster.objects.filter(task_status_desc = 'Rejected').first() #4
            task_action_status_instance_Partially_Approved = TaskActionStatusMaster.objects.filter(task_status_desc = 'Partially Approved').first() #2
            logger.info('Fetched action status instance for action Approved, Rejected and Partially Approved')

            buffer_master_tasks = TaskBufferMaster.objects.filter(task_instance_id = task_instance_id)
            logger.info('Fetched task from TaskBufferMaster model')

            #update BufferMaster # sending buffer data should not be required
            # get buffer data from buffer task table and insert into buffer master
            max_buffer_id =  BufferMaster.objects.order_by('buffer_id').last().buffer_id
            logger.info('Fetched max buffer id from Buffer Master')

            # set new buffer id
            if max_buffer_id:
                new_buffer_id = max_buffer_id + 1
            else:
                new_buffer_id = 1
            
            buffer_type_instances = BufferTypeMaster.objects.filter(is_valid = True)
            logger.info('fetched all valid buffer type instances')
            buffers_to_create = []
            buffers_to_update = []
            buffer_master_tasks_to_update = []
            for buffer in buffers_to_be_added:
                buffer_master_task = buffer_master_tasks.filter(id = buffer['tbmId']).first()
                buffer_master_task.approver_id = user_id
                buffer_master_task.approver_name =  user_name
                buffer_master_task.approved_on = date_time
                buffer_master_task.comments = buffer['cm']
                if buffer['ia'] is True:
                    if buffer['bid'] is None:
                        buffer_type_instance = buffer_type_instances.filter(buffer_type_id = buffer['bt_id']).first()
                        logger.info('fetched buffer type instance from  buffer_type_instances')
                    
                        buffers_to_create.append(
                                        BufferMaster(
                                            buffer_id = new_buffer_id,
                                            buffer_code = buffer['bcd'],
                                            buffer_desc = buffer['bd'],
                                            buffer_size = buffer['bsz'],
                                            slt = buffer['slt'],
                                            mlt = buffer['mlt'],
                                            is_blue = buffer['ib'],
                                            is_valid = True,
                                            buffer_type = buffer_type_instance
                                        )
                                )
                        new_buffer_id += 1
                    else:
                        buffer_instance = BufferMaster.objects.filter(buffer_id = buffer['bid']).first()
                        buffer_instance.is_valid = buffer['iv']
                        buffers_to_update.append(buffer_instance)

                    buffer_master_task.is_approved = True
                    buffer_master_task.status = task_action_status_instance_Approved             
                else:
                    buffer_master_task.is_approved = False
                    buffer_master_task.status = task_action_status_instance_Rejected

                buffer_master_tasks_to_update.append(buffer_master_task)

            fields_to_update_buffer_tasks = {   'is_approved',
                                                'approver_id',
                                                'approver_name',
                                                'status',
                                                'approved_on',
                                                'comments'
                                            }
            logger.info('collected new buffers to be added')

            #update task Instance
            task_instances = TaskInstances.objects.filter(task_id = task_id, id = task_instance_id, master_mapper_id = master_mapper_id)
            for task in task_instances:
                if len(buffers_to_create) == len(buffers_to_be_added):
                    task.task_status = task_action_status_instance_Approved
                elif len(buffers_to_create) == 0:
                    task.task_status = task_action_status_instance_Rejected
                else:
                    task.task_status = task_action_status_instance_Partially_Approved           

            logger.info('Fetched task instance to be updated and assigned task status')

            with transaction.atomic():
                TaskInstances.objects.bulk_update(task_instances, ['task_status'])
                TaskBufferMaster.objects.bulk_update(buffer_master_tasks_to_update, fields_to_update_buffer_tasks)
                if len(buffers_to_create) > 0:
                    BufferMaster.objects.bulk_create(buffers_to_create)
                if(len(buffers_to_update) > 0):
                    BufferMaster.objects.bulk_update(buffers_to_update, ['is_valid'])

            logger.info('Added buffers to buffer master')

            return api_response(msg='Buffer(s) added successfully', status_code=status.HTTP_200_OK)
           
        except Exception as ex:
            logger.error(f"Exception occurred in AddBufferMasterView: {str(ex)}")
            return api_response(error=f"Exception occurred in AddBufferMasterView : {str(ex)}", status_code=status.HTTP_400_BAD_REQUEST)


class GetMasterManagementDataView(APIView):

    @swagger_auto_schema(
        operation_description="Get data for Master Management UI",
         responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No data Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )

    def get(self, request):
        try:
            logger.info("Get data for Master Management UI started")    

            #get masters from Master_Mapper
            master_mapper_data = MasterMapper.objects.filter(is_valid = True).values('master_id','display_name')
            logger.info("Fetched Master mapper data")

            # Fetch column configuration data
            mdm_config_data =  MDMConfiguration.objects.filter(is_valid = True, visible = True).prefetch_related('master_mapper').values('id','display_name','visible','col_code','col_position','data_type','master_mapper__master_id')
            logger.info("Fetched MDM Configuration data")       

            #create mapper id and column confing map
            master_mapper_column_config_map = {}
            for data in mdm_config_data:
                if data['master_mapper__master_id'] not in master_mapper_column_config_map:
                    master_mapper_column_config_map[data['master_mapper__master_id']] = []         
                req_columns = {
                    'displayName' : data['display_name'],
                    'key' : data['col_code'],
                    'col_Position' : data['col_position'],
                    'visible' : data['visible'],
                    'dataType' : data['data_type']
                }                    
                master_mapper_column_config_map[data['master_mapper__master_id']].append(req_columns)
            logger.info("Created Master-Mapper Column-Config mapping")
            
            #create response data
            response_data = []
            for data in master_mapper_data:
                row =   {   
                            'id' : data['master_id'],
                            'name' : data['display_name'],
                            'fields' : master_mapper_column_config_map.get(data['master_id'])
                        }
                response_data.append(row)
            logger.info("Response data created")
            return api_response(response_data, msg="Master Management UI data fetched successfully", status_code=status.HTTP_200_OK)

        except Exception as ex:
            logger.error(f"Exception occurred in GetMasterManagementDataView: {str(ex)}")
            return api_response(error=f"Object does not exist: {str(ex)}", status_code=status.HTTP_400_BAD_REQUEST)
            
class GetBufferMasterForMasterMgmtView(APIView):
    @swagger_auto_schema(
        operation_description="Get BufferMaster data for Master Mgmt UI",
         manual_parameters=[
            openapi.Parameter('masterId', openapi.IN_QUERY, description="Master Id", type=openapi.TYPE_INTEGER),
        ],
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )

    def put(self, request):
        try:
            param_master_id = request.GET.get('masterId')
            logger.info('Read master id sent in parameter')
        
            filter_data = request.data
             #read MDM confog data
            master_mapper_data = MasterMapper.objects.filter(is_valid = True, master_id = param_master_id).values('id')
            master_mapper_id = master_mapper_data[0]['id'] #1
            logger.info('Fetched Master Mapper Id')

            #read MDM confog data
            mdm_config_data = MDMConfiguration.objects.filter(is_valid = True, master_mapper_id = master_mapper_id).values('col_code','table_field')
            logger.info('Fetched MDM Config data')
            buffer_data = BufferMaster.objects.prefetch_related('buffer_type').filter(is_valid = True).values('buffer_id','buffer_code','buffer_desc','buffer_size','slt','mlt','is_blue','buffer_type_id','buffer_type__buffer_type')
            logger.info('Fetched buffer master data')

            #get filtered buffer data
            filtered_buffer_data = filter_buffer_data_by_params_master_mgmt(buffer_data, filter_data)
            logger.info('Fetched filtered buffer data')

            # map table fields and get data according to col_code for each field 
            field_to_code_mapping = {entry['table_field']: entry['col_code'] for entry in mdm_config_data}
            col_code_wise_buffer_data = []
            for buffer_entry in filtered_buffer_data:
                new_entry = {}
                for key, value in buffer_entry.items():
                    # If the key matches a table_field, replace it with col_code
                    new_key = field_to_code_mapping.get(key, key)
                    new_entry[new_key] = value
                col_code_wise_buffer_data.append(new_entry)
            logger.info("created a buffer data collection based on column code")

            return api_response(col_code_wise_buffer_data, msg="Master Buffer data fetched successfully", status_code=status.HTTP_200_OK)         

        except Exception as e:
            logger.error(f"Exception occurred GetBufferMasterForMasterMgmtView: {str(e)}")
            return api_response(error=str(e), status_code=status.HTTP_400_BAD_REQUEST)

def filter_buffer_data_by_params_master_mgmt(queryset, filters):
          
    buffer_filters = {
        'buffer_code': filters.get('bcd', {}),
        'buffer_desc': filters.get('bd', {}),
        'buffer_size': filters.get('bsz', {}),
        'slt': filters.get('slt', {}),
        'mlt': filters.get('mlt', {}),
        'is_blue': filters.get('ib', {}),
        'buffer_type_id' : filters.get('bt', {}),
        'buffer_type__buffer_type' : filters.get('btype', {}),
    }
    if buffer_filters:
        return filter_data_by_params(queryset, buffer_filters)
    else:
        return queryset

class SaveBufferMasterDraftView(APIView):
    @swagger_auto_schema(
        operation_description="Save BufferMaster  draft for Master Mgmt UI",
        request_body=openapi.Schema(
            type=openapi.TYPE_ARRAY,
            items=openapi.Schema(
                type=openapi.TYPE_OBJECT,
                properties={
                    'mid': openapi.Schema(type=openapi.TYPE_INTEGER, description='Master Id'), #501
                    'unm': openapi.Schema(type=openapi.TYPE_STRING, description='User name'),
                    'uid': openapi.Schema(type=openapi.TYPE_STRING, description='User Id'),
                    'at': openapi.Schema(type=openapi.TYPE_STRING, description='Action Type'), # Add / Modify
                    'buffData':  openapi.Schema(
                        type=openapi.TYPE_ARRAY,
                        items=openapi.Schema(
                            type=openapi.TYPE_OBJECT,
                            properties={
                                'bcd': openapi.Schema(type=openapi.TYPE_STRING, description='Buffer Code'),
                                'bsz': openapi.Schema(type=openapi.TYPE_INTEGER, description='Buffer Size'),
                                'bd': openapi.Schema(type=openapi.TYPE_STRING, description='Buffer Description'),
                                'slt': openapi.Schema(type=openapi.TYPE_INTEGER, description='SLT'),
                                'mlt': openapi.Schema(type=openapi.TYPE_INTEGER, description='MLT'),
                                'ib': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is Blue Buffer'),
                                'bt': openapi.Schema(type=openapi.TYPE_INTEGER, description='Buffer Type Id'),
                                'err': openapi.Schema(type=openapi.TYPE_STRING, description='Error'),
                                'bid': openapi.Schema(type=openapi.TYPE_INTEGER, description='Buffer Id'),
                                'iv': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is Valid'), # Active/Inactive
                            },
                            required=['bcd', 'bsz','bd','slt','mlt','ib','bt','bid','iv']
                        )
                    )
                },
                required=['mid', 'unm', 'uid', 'at', 'buffData']
            )
        ),
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )

    def put(self, request):
        try:
            # read data sent in parameters
            for data in request.data:
                user_name = data.get('unm')
                user_id = data.get('uid')
                param_master_id = data.get('mid')
                action_type = data.get('at')
                buffers_to_be_added = data.get('buffData', [])
            logger.info('Read parameters for API')
         
            # read MDM config data
            master_mapper_data = MasterMapper.objects.filter(is_valid = True, master_id = param_master_id).values('id','master_name','display_name').first()
            logger.info('Fetched Master Mapper data')

            # get master mapper instance
            master_mapper_instance = MasterMapper.objects.filter(is_valid = True, master_id = param_master_id)[0]
            logger.info('Fetched Master Mapper instance')

            #get current date time
            date_time = datetime.now().strftime("%Y%m%d%H%M%S")
            new_draft_id = user_id +'_'+ date_time
            logger.info('current date time is assigned to a variable')

            #get action type instance
            action_type_instance = TaskActionTypeMaster.objects.filter(action_type_desc = action_type)[0]
            logger.info('Fetched action type instance')

            with transaction.atomic():
                    DraftInstances.objects.create(
                                                    draft_id= new_draft_id,
                                                    action_type=action_type_instance,
                                                    user_name= user_name,
                                                    user_id= user_id,
                                                    created_on = datetime.now(),
                                                    last_modified_on=datetime.now(),
                                                    search_keys = master_mapper_data['display_name'],
                                                    master_mapper = master_mapper_instance
                                                    )
                    #create draft buffer data instances
                    row_id = 1
                    buffer_draft_data_instances = []
                    for buffer in buffers_to_be_added:
                        buffer_draft_data_instance = BufferMasterDraft(
                                                    row_id=row_id,
                                                    buffer_code = buffer['bcd'],
                                                    buffer_size = buffer['bsz'],
                                                    buffer_desc = buffer['bd'],
                                                    slt = buffer['slt'],
                                                    mlt = buffer['mlt'],
                                                    is_blue = buffer['ib'],
                                                    buffer_type_id = buffer['bt'],
                                                    draft_instance_id = new_draft_id,
                                                    error = buffer['err'],
                                                    buffer_id = buffer['bid'],
                                                    is_active = buffer['iv']
                                                )
                        buffer_draft_data_instances.append(buffer_draft_data_instance)
                        row_id +=1
                    BufferMasterDraft.objects.bulk_create(buffer_draft_data_instances)
            logger.info('Draft instance and buffer data draft created')

            return api_response(msg='Buffer Draft saved successfully', status_code=status.HTTP_200_OK)

        except Exception as e:
            logger.error(f"Exception occurred SaveBufferMasterDraftView: {str(e)}")
            return api_response(error=str(e), status_code=status.HTTP_400_BAD_REQUEST)

class GetDraftInstancesView(APIView):
    @swagger_auto_schema(
        operation_description="Get Draft instances for Master Management UI",
        manual_parameters=[
            openapi.Parameter('uid', openapi.IN_QUERY, description="logged in user id", type=openapi.TYPE_STRING)
        ],
         responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No data Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )

    def get(self, request):
        try:
            logger.info("Get Draft Instances for Master Management UI started")

            param_user_id = request.GET.get('uid')
            logger.info('Read user Id parameter from Input')

            if not param_user_id:
                logger.error("User Id parameter is required")
                return api_response(error="User Id parameter is required", status_code=status.HTTP_400_BAD_REQUEST)
          
            draft_instances = DraftInstances.objects.filter(user_id = param_user_id).prefetch_related('master_mapper').annotate(mmid = F('master_mapper__id'), mid= F('master_mapper__master_id'), mnm = F('master_mapper__master_name'), dnm=F('master_mapper__display_name')).prefetch_related('action_type').values('draft_id','action_type__action_type_desc','user_id','user_name','last_modified_on','search_keys','created_on','mmid','mid','mnm','dnm')

            #create response data
            response_data = []
            for instance in draft_instances:
                row =   {  
                            'did': instance['draft_id'],
                            'at': instance['action_type__action_type_desc'],
                            'uid': instance['user_id'],
                            'unm': instance['user_name'],
                            'lm': instance['last_modified_on'],
                            'sk': instance['search_keys'],
                            'co': instance['created_on'],
                            'mmid': instance['mmid'],
                            'mid': instance['mid'],
                            'mnm': instance['mnm'],
                            'dnm': instance['dnm']
                        }
                response_data.append(row)
            logger.info("Response data created")

            return api_response(response_data, msg="Draft Instances fetched successfully", status_code=status.HTTP_200_OK)

        except Exception as ex:
            logger.error(f"Exception occurred in GetDraftInstancesView: {str(ex)}")
            return api_response(error=f"Object does not exist: {str(ex)}", status_code=status.HTTP_400_BAD_REQUEST)

class GetBufferDraftDataView(APIView):
    pagination = CustomPagination
    @swagger_auto_schema(
        operation_description="Get Buffer Draft data for Master Management UI",
        manual_parameters=[
            openapi.Parameter('did', openapi.IN_QUERY, description="Draft Id", type=openapi.TYPE_STRING),
            openapi.Parameter('mid', openapi.IN_QUERY, description="Master Id", type=openapi.TYPE_INTEGER)
        ],
         responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No data Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )

    def get(self, request):
        try:
            logger.info("Get buffer draft data for Master Management UI started")    
            buffer_draft_instance_id =  request.GET.get('did')
            logger.info('Read Draft id from parameter')

            #get buffer draft data
            buffer_draft_data = BufferMasterDraft.objects.filter(draft_instance_id = buffer_draft_instance_id).prefetch_related('buffer_type').values('row_id','buffer_code','buffer_size','buffer_desc','slt','mlt','is_blue','buffer_type__buffer_type_id','buffer_type__buffer_type','buffer_type__buffer_type_desc','draft_instance_id','error','buffer_id','is_active')
            logger.info('Fetched buffer draft data')

            #create response data
            response_data = []
            for buffer in buffer_draft_data:
                row =   {  
                            'rid': buffer['row_id'],
                            'bcd': buffer['buffer_code'],
                            'bsz': buffer['buffer_size'],
                            'bd': buffer['buffer_desc'],
                            'slt': buffer['slt'],
                            'mlt': buffer['mlt'],
                            'ib': buffer['is_blue'],
                            'bt': buffer['buffer_type__buffer_type_id'],
                            'err': buffer['error'],
                            'bid': buffer['buffer_id'],
                            'iv': buffer['is_active']
                        }
                response_data.append(row)
            logger.info("Response data created")

            paginator = CustomPagination()
            paginated_response_data = paginator.paginate_queryset(response_data, request)

            return paginator.get_paginated_response(paginated_response_data, msg="Buffer draft data fetched successfully", status_code=status.HTTP_200_OK)

        except Exception as ex:
            logger.error(f"Exception occurred in GetBufferDraftDataView: {str(ex)}")
            return api_response(error=f"Object does not exist: {str(ex)}", status_code=status.HTTP_400_BAD_REQUEST)

class SaveBufferMasterTaskView(APIView):
    @swagger_auto_schema(
        operation_description="Save BufferMaster task for Master Mgmt UI",
        request_body=openapi.Schema(
            type=openapi.TYPE_OBJECT,
            properties={
                'mid': openapi.Schema(type=openapi.TYPE_INTEGER, description='Master Id'), #501
                'unm': openapi.Schema(type=openapi.TYPE_STRING, description='User Name'),
                'uid': openapi.Schema(type=openapi.TYPE_STRING, description='User Id'),                
                'buffData':  openapi.Schema(
                    type=openapi.TYPE_ARRAY,
                    items=openapi.Schema(
                        type=openapi.TYPE_OBJECT,
                        properties={
                            'bcd': openapi.Schema(type=openapi.TYPE_STRING, description='Buffer Code'),
                            'bsz': openapi.Schema(type=openapi.TYPE_INTEGER, description='Buffer Size'),
                            'bd': openapi.Schema(type=openapi.TYPE_STRING, description='Buffer Description'),
                            'slt': openapi.Schema(type=openapi.TYPE_INTEGER, description='SLT'),
                            'mlt': openapi.Schema(type=openapi.TYPE_INTEGER, description='MLT'),
                            'ib': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is Blue Buffer'),
                            'bt': openapi.Schema(type=openapi.TYPE_INTEGER, description='Buffer Type Id'),
                            'bid': openapi.Schema(type=openapi.TYPE_INTEGER, description='Buffer Id'),
                            'iv': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is Valid'), # Active/ Inactive Status
                        },
                        required=['bcd', 'bsz', 'bd', 'slt', 'mlt', 'ib', 'bt','bid','iv']
                    )
                )
            },
            required=['mid', 'unm', 'uid', 'buffData']

        ),
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )

    def put(self, request):
        try:
            # this api will save data in TaskInstances and TaskBufferMaster model
            # read data sent in parameters
            approvers = request.data.get('all_users')
            user_id = request.data.get('uid')
            user_name = request.data.get('unm')
            param_master_id = request.data.get('mid') #501
            buffers_to_be_added = request.data.get('buffData', [])
            logger.info('Read parameters for API')

            #get comma separated approver id list from approvers
            approver_id_list = ','.join(str(approver['id']) for approver in approvers)
            # get master mapper instance
            master_mapper_instance = MasterMapper.objects.filter(is_valid = True, master_id = param_master_id).first()
            logger.info('Fetched Master Mapper instance')

            #get task status instance
            task_status_instance = TaskActionStatusMaster.objects.filter(task_status_desc = 'Pending').first()
            logger.info('Fetched Task Status instance')
            
            #get current date time
            date_time = datetime.now().strftime("%Y%m%d%H%M%S")
            new_task_id = user_id +'_'+ date_time
            logger.info('current date time is assigned to a variable')

            #get action type instance
            action_type_instance = TaskActionTypeMaster.objects.filter(action_type_desc='Add').first()
            logger.info('Fetched action type instance')

            #create draft buffer data instances
            buffer_task_instances = []         
            buffer_type_instances = BufferTypeMaster.objects.filter(is_valid = True)
            with transaction.atomic():
                    TaskInstances.objects.create(
                        task_id=new_task_id,
                        created_on=datetime.now(),
                        task_name='Add - Buffer Master',
                        approver_ids = approver_id_list,
                        requester_id=user_id,
                        requester_name=user_name,
                        task_status=task_status_instance,
                        master_mapper=master_mapper_instance,
                        action_type=action_type_instance
                    )
                    logger.info('Task Instance created')
                    new_task_instance = TaskInstances.objects.filter(task_id = new_task_id).first()
                    logger.info('Fetched new Task Instance')

                    for buffer in buffers_to_be_added:
                        buffer_instance = None
                        if buffer['bid'] is not None:
                            buffer_instance = BufferMaster.objects.filter(buffer_id = buffer['bid']).first()
                        buffer_type_instance = buffer_type_instances.filter(buffer_type_id = buffer['bt']).first()
                        buffer_task_instance =  TaskBufferMaster(
                                                    task_instance = new_task_instance,
                                                    buffer_code = buffer['bcd'],
                                                    buffer_size = buffer['bsz'],
                                                    buffer_desc = buffer['bd'],
                                                    slt = buffer['slt'],
                                                    mlt = buffer['mlt'],
                                                    is_blue = buffer['ib'],
                                                    buffer = buffer_instance,
                                                    is_active = buffer['iv'],
                                                    buffer_type = buffer_type_instance,
                                                    status = task_status_instance,
                                                    comments = None,
                                                    approver_id = None,
                                                    approver_name = None,
                                                    is_approved = False,
                                                    approved_on = None
                                                )
                        buffer_task_instances.append(buffer_task_instance)

                    TaskBufferMaster.objects.bulk_create(buffer_task_instances)
                    logger.info('Buffer master tasks created')
            logger.info('Buffer master task Instance and Tasks saved')

            return api_response(msg='Buffer master tasks saved successfully', status_code=status.HTTP_200_OK)
        except Exception as ex:
            logger.error(f"Exception occurred in SaveBufferMasterTaskView: {str(ex)}")
            return api_response(error=f"Object does not exist: {str(ex)}", status_code=status.HTTP_400_BAD_REQUEST)

class UpdateBufferMasterDraftView(APIView):
    @swagger_auto_schema(
        operation_description="Update Buffer Master Draft for Master Mgmt UI",
        request_body=openapi.Schema(
            type=openapi.TYPE_ARRAY,
            items=openapi.Schema(
                type=openapi.TYPE_OBJECT,
                properties={
                    'did': openapi.Schema(type=openapi.TYPE_STRING, description='Draft instance id'),
                    'buffData':  openapi.Schema(
                        type=openapi.TYPE_ARRAY,
                        items=openapi.Schema(
                            type=openapi.TYPE_OBJECT,
                            properties={
                                'rid': openapi.Schema(type=openapi.TYPE_STRING, description='row id of particular instance'),
                                'bcd': openapi.Schema(type=openapi.TYPE_STRING, description='Buffer Code'),
                                'bsz': openapi.Schema(type=openapi.TYPE_INTEGER, description='Buffer Size'),
                                'bd': openapi.Schema(type=openapi.TYPE_STRING, description='Buffer Description'),
                                'slt': openapi.Schema(type=openapi.TYPE_INTEGER, description='SLT'),
                                'mlt': openapi.Schema(type=openapi.TYPE_INTEGER, description='MLT'),
                                'ib': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is Blue Buffer'),
                                'bt': openapi.Schema(type=openapi.TYPE_INTEGER, description='Buffer Type Id'),
                                'err': openapi.Schema(type=openapi.TYPE_STRING, description='Error'),
                                'bid': openapi.Schema(type=openapi.TYPE_INTEGER, description='Buffer Id'),
                                'iv': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is Active'),
                            },
                            required=['rid','bcd', 'bsz','bd','slt','mlt','ib','bt','bid','iv']
                        )
                    )
                },
                required=['did','buffData']
            )
        ),

        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )        
    
    def put(self, request):
        try:
            # this api will update buffer draft saved
            # read data sent in parameters
            for data in request.data:
                draft_instance_id = data.get('did')
                buffers_to_be_updated = data.get('buffData', [])
            logger.info('Read parameters for API')
         
            draft_instance_to_update =[]
            draft_instance = DraftInstances.objects.filter(draft_id=draft_instance_id).first()
            logger.info('Fetched draft instance to be updated')
            draft_instance.last_modified_on = datetime.now()
            draft_instance_to_update.append(draft_instance)

            buffer_type_instances = BufferTypeMaster.objects.filter(is_valid = True)
            logger.info('Fetched all valid buffer type instances')
            buffer_draft_data_instances = BufferMasterDraft.objects.filter(draft_instance_id=draft_instance_id)
            logger.info('Fetched buffer draft data instances to be updated')

            buffer_draft_instances_to_update = []
            for buffer in buffers_to_be_updated:
                buffer_instance = None
                if buffer['bid'] is not None:
                    buffer_instance = BufferMaster.objects.filter(buffer_id = buffer['bid']).first()
                buffer_draft_instance = buffer_draft_data_instances.filter(row_id = buffer['rid']).first()
                buffer_draft_instance.buffer_code = buffer['bcd']
                buffer_draft_instance.buffer_desc = buffer['bd']
                buffer_draft_instance.buffer_size = buffer['bsz']
                buffer_draft_instance.slt = buffer['slt']
                buffer_draft_instance.mlt = buffer['mlt']
                buffer_draft_instance.is_blue = buffer['ib']
                buffer_draft_instance.buffer = buffer_instance
                buffer_draft_instance.is_active = buffer['iv']
                buffer_draft_instance.buffer_type = buffer_type_instances.filter(buffer_type_id = buffer['bt']).first()
                buffer_draft_instance.error = buffer['err']
                buffer_draft_instances_to_update.append(buffer_draft_instance)

            fields_to_update_buffer_draft = {'buffer_code',
                                             'buffer_desc',
                                             'buffer_size',
                                             'mlt',
                                             'is_blue',
                                             'buffer_type',
                                             'error',
                                             'buffer_id',
                                             'is_active'
                                             }
            with transaction.atomic():
                DraftInstances.objects.bulk_update(draft_instance_to_update, ['last_modified_on'])
                BufferMasterDraft.objects.bulk_update(buffer_draft_instances_to_update, fields_to_update_buffer_draft)
                logger.info('Updated draft instance and buffer draft data')

            return api_response(msg='Buffer master draft updated successfully', status_code=status.HTTP_200_OK)

        except Exception as e:
            logger.error(f"Exception occurred UpdateBufferMasterDraftView: {str(e)}")
            return api_response(error=str(e), status_code=status.HTTP_400_BAD_REQUEST)

class GetTasksView(APIView):
    @swagger_auto_schema(
        operation_description="Get Task Instances for Master Management UI",
         responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No data Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )

    def get(self, request):
        try:
            logger.info("Get Task Instances for Master Management UI started") 

            task_statuses = TaskActionStatusMaster.objects.values('task_status_id','task_status_desc')
            task_status_list = []
            for task_status in task_statuses:
                if 'pending' in task_status['task_status_desc'].lower() or 'partial' in task_status['task_status_desc'].lower():
                    task_status_list.append(task_status['task_status_desc'])
          
            task_instances = TaskInstances.objects.prefetch_related('master_mapper').annotate(mmid=F('master_mapper__id'), mid=F('master_mapper__master_id'), mnm=F('master_mapper__master_name'), dnm=F('master_mapper__display_name')).prefetch_related('task_status').annotate(
                tsd=F('task_status__task_status_desc')).filter(task_status__task_status_desc__in=task_status_list).values('id', 'task_id', 'task_name', 'approver_ids', 'requester_id', 'requester_name', 'task_status', 'tsd', 'created_on', 'mmid', 'mid', 'mnm', 'dnm')
            #create response data
            response_data = []
            for instance in task_instances:
                row =   {  
                            'tid': instance['task_id'],
                            'tnm': instance['task_name'],
                            'a_ids': instance['approver_ids'],
                            'r_id': instance['requester_id'],
                            'r_nm': instance['requester_name'],
                            'st': instance['task_status'],
                            'std':instance['tsd'],
                            'co': instance['created_on'],
                            'mm_id': instance['mmid'],
                            'mid': instance['mid'],
                            'mnm': instance['mnm'],
                            'mdnm': instance['dnm']
                        }
                response_data.append(row)
            logger.info("Response data created")

            return api_response(response_data, msg="Task Instances fetched successfully", status_code=status.HTTP_200_OK)

        except Exception as ex:
            logger.error(f"Exception occurred in GetTasksView: {str(ex)}")
            return api_response(error=f"Object does not exist: {str(ex)}", status_code=status.HTTP_400_BAD_REQUEST)

class GetAllReportDataView(APIView):
    @swagger_auto_schema(
        operation_description="Get all report details data",
        responses={
            200: openapi.Response(description="ok"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )
    def get(self, request):
        try:
            reports_path = "Downloads\ReportPaths.json"
            with open(reports_path, 'r') as file:
                json_file = file.read()
                report_data = json.loads(json_file)
            if report_data is not None:
                return api_response(data = report_data,msg="Report data has been fetched successfully",status_code=status.HTTP_200_OK)
        except Exception as e:
            return api_response(msg=f'An exception has occurred in getting all report data due to {str(e)}',status_code=status.HTTP_400_BAD_REQUEST)
            
class DownloadReportFileView(APIView):
    @swagger_auto_schema(
        operation_description="Download report data",
        manual_parameters=[
            openapi.Parameter('report_name', openapi.IN_QUERY, description="Report Name to download file", type=openapi.TYPE_STRING)
        ],
        responses={
            200: openapi.Response(description="File downloaded successfully"),
            404: openapi.Response(description="File not found"),
            400: openapi.Response(description="Bad Request")
        }
    )
    def get(self, request):
        try:
            report_name = request.GET.get('report_name')

            if not report_name:
                return api_response(msg="Report name is required", status_code=status.HTTP_400_BAD_REQUEST)

            reports_path = "Downloads/ReportPaths.json"
            logger.info("Reports path details loaded")

            with open(reports_path, 'rb') as file:
                report_data = json.load(file)            
            if report_data and report_name in report_data:
                current_report = report_data[report_name]
                file_name = current_report.get("downloadName")
                file_path = current_report.get("path")

                if os.path.exists(file_path):
                    file_bytes = open(file_path, 'rb')
                    content_type = current_report.get("fileType", 'application/octet-stream')
                    if file_name.endswith('.zip'):
                        content_type = 'application/zip'
                    response = FileResponse(file_bytes, content_type=content_type)
                    response['Content-Disposition'] = f'attachment; filename="{file_name}"'
                    logger.info("File has been attached to the headers of the repsonse")

                    return response
                else:
                    logger.info("File with the given report name is not found")
                    return api_response(msg="File not found for the given report name", status_code=status.HTTP_404_NOT_FOUND)
            else:
                return api_response(msg = "File not found", status_code=status.HTTP_404_NOT_FOUND)

        except Exception as e:
            logging.error(f"An exception occurred: {str(e)}")
            return api_response(msg =f'An exception occurred: {str(e)}', status_code=status.HTTP_400_BAD_REQUEST)

class GetCCRMasterForMasterMgmtView(APIView):
    @swagger_auto_schema(
        operation_description="Get CCR Master data for Master Mgmt UI",
         manual_parameters=[
            openapi.Parameter('masterId', openapi.IN_QUERY, description="Master Id", type=openapi.TYPE_INTEGER), #502
        ],
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )

    def put(self, request):
        try:
            param_master_id = request.GET.get('masterId')
            logger.info('Read master id sent in parameter')
        
            filter_data = request.data
            logger.info('Fetched Filter data')
             #read MDM confog data
            master_mapper_data = MasterMapper.objects.filter(is_valid = True, master_id = param_master_id).values('id')
            master_mapper_id = master_mapper_data[0]['id']
            logger.info('Fetched Master Mapper Id')

            #read MDM confog data
            mdm_config_data = MDMConfiguration.objects.filter(is_valid = True, master_mapper_id = master_mapper_id).values('col_code','table_field')
            logger.info('Fetched MDM Config data')
            ccr_data = CCRMaster.objects.filter(is_valid=True).prefetch_related('ccr_group').prefetch_related('plant').prefetch_related('dept').values('ccr_id', 'ccr_code', 'ccr_name', 'capacity_per_day', 'working_hours_per_day', 'schedule_horizon',
                                 'fol_horizon', 'residual_buffer', 'ccr_attr1', 'ccr_attr2', 'ccr_attr3', 'ccr_attr4', 'ccr_attr5', 
                                  'ccr_attr6', 'ccr_attr7', 'ccr_attr8', 'ccr_attr9', 'ccr_attr10', 'ccr_group', 'plant', 'dept', 
                                   'cumulative_wip_limit','plant__plant_name','dept__dept_name','ccr_group__ccr_group_name')
            logger.info('Fetched ccr master data')
    
           #get filtered buffer data
            filtered_ccr_data = filter_ccr_data_by_params_master_mgmt(ccr_data, filter_data)
            logger.info('Fetched filtered buffer data')

            # map table fields and get data according to col_code for each field 
            field_to_code_mapping = {entry['table_field']: entry['col_code'] for entry in mdm_config_data}
            col_code_wise_ccr_data = []
            for ccr_entry in filtered_ccr_data:
                new_entry = {}
                for key, value in ccr_entry.items():
                    # If the key matches a table_field, replace it with col_code
                    new_key = field_to_code_mapping.get(key, key)
                    new_entry[new_key] = value
                col_code_wise_ccr_data.append(new_entry)
            logger.info("created a buffer data collection based on column code")

            return api_response(col_code_wise_ccr_data, msg="Master CCR data fetched successfully", status_code=status.HTTP_200_OK)         

        except Exception as e:
            logger.error(f"Exception occurred GetCCRMasterForMasterMgmtView: {str(e)}")
            return api_response(error=str(e), status_code=status.HTTP_400_BAD_REQUEST)

def filter_ccr_data_by_params_master_mgmt(queryset, filters):
    ccr_filters = {
        'ccr_code': filters.get('ccd', {}),
        'ccr_name': filters.get('cnm', {}),
        'capacity_per_day': filters.get('cpd', {}),
        'working_hrs_per_day': filters.get('whpd', {}),
        'scheduling_horizon': filters.get('sh', {}),
        'fol_horizon': filters.get('fh', {}),
        'residual_buffer' : filters.get('rb', {}),
        'ccr_attr1' : filters.get('a1', {}),
        'ccr_attr2' : filters.get('a2', {}),
        'ccr_attr3' : filters.get('a3', {}),
        'ccr_attr4' : filters.get('a4', {}),
        'ccr_attr5' : filters.get('a5', {}),
        'ccr_attr6' : filters.get('a6', {}),
        'ccr_attr7' : filters.get('a7', {}),
        'ccr_attr8' : filters.get('a8', {}),
        'ccr_attr9' : filters.get('a9', {}),
        'ccr_attr10' : filters.get('a10', {}),
        'plant' : filters.get('pl', {}),
        'dept' : filters.get('dp', {}),
        'ccr_group' : filters.get('cgid', {}),
        'plant__plant_name' : filters.get('plnm', {}),
        'dept__dept_name' : filters.get('dpnm', {}),
        'ccr_group__ccr_group_name' : filters.get('cgnm', {}),
        'cumulative_wip_limit' : filters.get('cwl',{})
    }
    if ccr_filters:
        return filter_data_by_params(queryset, ccr_filters)
    else:
        return queryset

class SaveCCRMasterTaskView(APIView):
    @swagger_auto_schema(
        operation_description="Save CCR Master task for Master Mgmt UI",
        request_body=openapi.Schema(
            type=openapi.TYPE_OBJECT,
            properties={
                'mid': openapi.Schema(type=openapi.TYPE_INTEGER, description='Master Id'), # 502
                'unm': openapi.Schema(type=openapi.TYPE_STRING, description='User name'),
                'uid': openapi.Schema(type=openapi.TYPE_STRING, description='User id'),
                'ccrData':  openapi.Schema(
                    type=openapi.TYPE_ARRAY,
                    items=openapi.Schema(
                        type=openapi.TYPE_OBJECT,
                        properties={
                            'ccd': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Code'),
                            'cnm': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Name'),
                            'cpd': openapi.Schema(type=openapi.TYPE_NUMBER, description='Capacity per day'),
                            'whpd': openapi.Schema(type=openapi.TYPE_NUMBER, description='Working hrs per day'),
                            'sh': openapi.Schema(type=openapi.TYPE_INTEGER, description='Scheduling Horizon'),
                            'fh': openapi.Schema(type=openapi.TYPE_INTEGER, description='FOL Horizon'),
                            'rb': openapi.Schema(type=openapi.TYPE_NUMBER, description='Residual Buffer'),
                            'plid': openapi.Schema(type=openapi.TYPE_INTEGER, description='Plant Id'),
                            'dpid': openapi.Schema(type=openapi.TYPE_INTEGER, description='Department Id'),
                            'cgid': openapi.Schema(type=openapi.TYPE_INTEGER, description='CCR Group Id'),
                            'a1': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Attr 1'),
                            'a2': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Attr 2'),
                            'a3': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Attr 3'),
                            'a4': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Attr 4'),
                            'a5': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Attr 5'),
                            'a6': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Attr 6'),
                            'a7': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Attr 7'),
                            'a8': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Attr 8'),
                            'a9': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Attr 9'),
                            'a10': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Attr 10'),
                            'cwl': openapi.Schema(type=openapi.TYPE_INTEGER, description='Cumulative WIP Limit'),
                            'cid' : openapi.Schema(type=openapi.TYPE_INTEGER, description='CCR Id'),
                            'iv' : openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is Active'),
                        },
                        required=['ccd', 'cnm', 'cpd', 'whpd', 'sh', 'fh', 'rb', 'plid',
                                  'dpid','cgid', 'a1', 'a2', 'a3', 'a4', 'a5', 'a6', 'a7', 'a8', 'a9', 'a10','cwl','cid','iv']
                    )
                )
            },
            required=['mid', 'unm', 'uid', 'ccrData']

        ),
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )
    

    def put(self, request):
        try:
            # this api will save data in TaskInstances and TaskCCRMaster model
            # read data sent in parameters
            user_id = request.data.get('uid')
            user_name = request.data.get('unm')
            param_master_id = request.data.get('mid')  # 502
            ccrs_to_be_added = request.data.get('ccrData', [])
            approvers = request.data.get('all_users')
            logger.info('Read parameters for API')

            #get comma separated approver id list from approvers
            approver_id_list = ','.join(str(approver['id']) for approver in approvers)

            # get master mapper instance
            master_mapper_instance = MasterMapper.objects.filter(is_valid=True, master_id=param_master_id).first()
            logger.info('Fetched Master Mapper instance')

            # get task status instance
            task_status_instance = TaskActionStatusMaster.objects.filter(task_status_desc='Pending').first()
            logger.info('Fetched Task Status instance')

            # get current date time
            date_time = datetime.now().strftime("%Y%m%d%H%M%S")
            new_task_id = user_id + '_' + date_time
            logger.info('current date time is assigned to a variable')

            # get action type instance
            action_type_instance = TaskActionTypeMaster.objects.filter(action_type_desc='Add').first()
            logger.info('Fetched action type instance')

            # create draft buffer data instances
            ccr_grp_instances = CCRGroupMaster.objects.filter(is_valid = True)
            logger.info('Fetched all valid  CCR Group instances')
            plant_instances = PlantMaster.objects.filter(is_valid = True)
            logger.info('Fetched all valid  Plant instances')
            dept_instances = DeptMaster.objects.filter(is_valid = True)
            logger.info('Fetched all valid  Department instances')
            ccr_task_instances = []
            with transaction.atomic():
                    TaskInstances.objects.create(
                        task_id=new_task_id,
                        created_on=datetime.now(),
                        task_name='Add - CCR Master',
                        approver_ids=approver_id_list,
                        requester_id=user_id,
                        requester_name=user_name,
                        task_status=task_status_instance,
                        master_mapper=master_mapper_instance,
                        action_type=action_type_instance
                    )
                    logger.info('Task Instance created')
                    new_task_instance = TaskInstances.objects.filter(task_id = new_task_id).first()
                    logger.info('Fetched new Task Instance')

                    for ccr in ccrs_to_be_added:
                        ccr_instance = None
                        if ccr['cid'] is not None:
                            ccr_instance = CCRMaster.objects.filter(ccr_id = ccr['cid']).first()
                        ccr_grp_instance = ccr_grp_instances.filter(ccr_group_id = ccr['cgid']).first()
                        logger.info('Fetched CCR Group instance')
                        plant_instance = plant_instances.filter(plant_id = ccr['plid']).first()
                        logger.info('Fetched plant instance')
                        dept_instance = dept_instances.filter(dept_id = ccr['dpid']).first()
                        logger.info('Fetched department instance')
                        ccr_task_instance =  TaskCCRMaster(
                                                    task_instance = new_task_instance,
                                                    ccr_code = ccr['ccd'],
                                                    ccr_name = ccr['cnm'],
                                                    capacity_per_day = ccr['cpd'],
                                                    working_hrs_per_day = ccr['whpd'],
                                                    scheduling_horizon = ccr['sh'],
                                                    fol_horizon = ccr['fh'],
                                                    residual_buffer = ccr['rb'],
                                                    plant = plant_instance,
                                                    dept = dept_instance,
                                                    ccr_group = ccr_grp_instance,
                                                    ccr_attr1 = ccr['a1'],
                                                    ccr_attr2 = ccr['a2'],
                                                    ccr_attr3 = ccr['a3'],
                                                    ccr_attr4 = ccr['a4'],
                                                    ccr_attr5 = ccr['a5'],
                                                    ccr_attr6 = ccr['a6'],
                                                    ccr_attr7 = ccr['a7'],
                                                    ccr_attr8 = ccr['a8'],
                                                    ccr_attr9 = ccr['a9'],
                                                    ccr_attr10 = ccr['a10'],
                                                    cumulative_wip_limit = ccr['cwl'],
                                                    status = task_status_instance,
                                                    comments = None,
                                                    approver_id = None,
                                                    approver_name = None,
                                                    is_approved = False,
                                                    approved_on = None,
                                                    ccr = ccr_instance,
                                                    is_active = ccr['iv']
                                                )
                        ccr_task_instances.append(ccr_task_instance)
                    
                    TaskCCRMaster.objects.bulk_create(ccr_task_instances)
                    logger.info('CCR master tasks created')
            logger.info('CCR master tasks saved')

            return api_response(msg='CCR master tasks saved successfully', status_code=status.HTTP_200_OK)

        except Exception as ex:
            logger.error(f"Exception occurred in SaveCCRMasterTaskView: {str(ex)}")
            return api_response(error=f"Object does not exist: {str(ex)}", status_code=status.HTTP_400_BAD_REQUEST)

class GetTaskByIdView(APIView):
    pagination = CustomPagination
    @swagger_auto_schema(
        operation_description='Get Task by Id for Master Management UI',
        manual_parameters=[
            openapi.Parameter('tid', openapi.IN_QUERY,
                              type=openapi.TYPE_STRING, description='task id'), # requesterId_datetime           
        ],
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )
    def get(self, request):
        try:
            # this api will return no.of records against particular task instance. 
            # If task instance is not provided the this api will return all task data of provided master (mmid)
            logger.info("Get Task by id for Master Management UI started")    

            # read data sent in parameters
            task_id = request.GET.get('tid') # requesterId_datetime
            master_mapper_id = request.GET.get('mmid')
            logger.info('Read parameters for API')

            #get task instaces
            filter_condition = {}
            if task_id is not None:
                filter_condition = {'task_id' : task_id}
            #master_mapper_id = master_mapper_id,
            task_instance = TaskInstances.objects.filter(**filter_condition).prefetch_related('master_mapper').values('id','task_id','master_mapper__master_name','master_mapper__display_name')
            logger.info('Fetched task data based on task id and master mapper id')

            #get master name
            master_name = task_instance[0]['master_mapper__display_name']
            logger.info('Get master name into master_name')

            #create response data
            if 'buff' in master_name.lower():
                buffer_task_view = GetBufferTaskByIdView()
                buffer_task_request = request
                buffer_task_request.GET = request.GET.copy()
                buffer_task_request.GET['taskId'] = task_id
                task_data_response = buffer_task_view.get(request=buffer_task_request)
                if task_data_response.status_code != status.HTTP_200_OK:
                    raise Exception("Buffer task data fetching failed")
            if 'ccr' in master_name.lower():
                ccr_task_view = GetCCRTaskByIdView()
                ccr_task_request = request
                ccr_task_request.GET = request.GET.copy()
                ccr_task_request.GET['taskId'] = task_id
                task_data_response = ccr_task_view.get(request=ccr_task_request)
                if task_data_response.status_code != status.HTTP_200_OK:
                    raise Exception("CCR task data fetching failed")
            if 'poogi' in master_name.lower():
                poogi_reason_task_view = GetPoogiReasonMasterTaskByIdView()
                poogi_reason_task_request = request
                poogi_reason_task_request.GET = request.GET.copy()
                poogi_reason_task_request.GET['taskId'] = task_id
                task_data_response = poogi_reason_task_view.get(request=poogi_reason_task_request)
                if task_data_response.status_code != status.HTTP_200_OK:
                    raise Exception("Poogi Reason task data fetching failed")
            if 'calendar' in master_name.lower() or 'holiday' in master_name.lower():
                calendar_task_view = GetCalendarTaskByIdView()
                calendar_task_request = request
                calendar_task_request.GET = request.GET.copy()
                calendar_task_request.GET['taskId'] = task_id
                task_data_response = calendar_task_view.get(request=calendar_task_request)
                if task_data_response.status_code != status.HTTP_200_OK:
                    raise Exception("Calendar task data fetching failed")            

            logger.info("Response data created")

            paginator = CustomPagination()
            paginated_response_data = paginator.paginate_queryset(task_data_response.data.get('data'), request)

            return paginator.get_paginated_response(paginated_response_data, msg="Task Instances fetched successfully", status_code=status.HTTP_200_OK)

        except Exception as ex:
            logger.error(f"Exception occurred in GetTaskByIdView: {str(ex)}")
            return api_response(error=f"Object does not exist: {str(ex)}", status_code=status.HTTP_400_BAD_REQUEST)

class GetBufferTaskByIdView(APIView):
    @swagger_auto_schema(
        operation_description='Get Buffer Task by Id for Master Management UI',
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )
    def get(self, request):
        try:
            logger.info('Get Buffer Task by id for Master Management UI started')    

            # read data sent in parameters
            task_id = request.GET.get('taskId') # requesterId_datetime            
            logger.info('Read parameters for API')

            filter_condition = {}
            if task_id is not None:
                filter_condition = {'task_instance__task_id' : task_id}

            response_data = []
            #create response data            
            tasks = TaskBufferMaster.objects.prefetch_related('buffer_type').prefetch_related('task_instance').filter(**filter_condition).values('id','task_instance__id','task_instance__task_id','task_instance__master_mapper_id','buffer_code','buffer_desc','buffer_size','slt','mlt','is_blue','is_approved','buffer_type_id','buffer_type__buffer_type_desc','comments','approver_id','approver_name','approved_on','buffer_id','is_active')
            for task in tasks:
                row =   {
                            'tbmId': task['id'],  
                            'bcd': task['buffer_code'],
                            'bsz': task['buffer_size'],
                            'bd': task['buffer_desc'],
                            'slt': task['slt'],
                            'mlt': task['mlt'],
                            'ib': task['is_blue'],
                            'bt_id': task['buffer_type_id'],
                            'bt': task['buffer_type__buffer_type_desc'],
                            'cm': task['comments'],
                            'ia': task['is_approved'],
                            'aid': task['approver_id'],
                            'anm': task['approver_name'],
                            'aon': task['approved_on'],
                            'ti_id': task['task_instance__id'],
                            'tid': task['task_instance__task_id'],
                            'mmid': task['task_instance__master_mapper_id'],
                            'bid': task['buffer_id'],
                            'iv': task['is_active']
                        }
                response_data.append(row)
            logger.info("Response data created")

            return api_response(data = response_data, msg="Buffer task data fetched successfully", status_code=status.HTTP_200_OK)

        except Exception as ex:
            logger.error(f"Exception occurred in GetTaskByIdView: {str(ex)}")
            return api_response(error=f"Object does not exist: {str(ex)}", status_code=status.HTTP_400_BAD_REQUEST)

class GetCCRTaskByIdView(APIView):
    pagination = CustomPagination
    @swagger_auto_schema(
        operation_description='Get CCR Task by Id for Master Management UI',
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )
    def get(self, request):
        try:
            logger.info("Get CCR Task by id for Master Management UI started")    

            # read data sent in parameters
            task_id = request.GET.get('taskId') # requesterId_datetime
            logger.info('Read parameters for API')

            filter_condition = {}
            if task_id is not None:
                filter_condition = {'task_instance__task_id' : task_id}

            response_data = []
            #create response data            
            tasks = TaskCCRMaster.objects.prefetch_related('ccr_group').prefetch_related('task_instance').filter(**filter_condition).prefetch_related('plant').prefetch_related('dept').values('id', 'task_instance__id', 'task_instance__task_id', 'task_instance__master_mapper_id', 'ccr_code', 'ccr_name', 'capacity_per_day', 'working_hrs_per_day', 'scheduling_horizon', 'fol_horizon',               
                                                                                                                                                                                                     'residual_buffer', 'ccr_attr1', 'ccr_attr2', 'ccr_attr3', 'ccr_attr4', 'ccr_attr5', 'ccr_attr6', 'ccr_attr7', 'ccr_attr8', 'ccr_attr9', 'ccr_attr10', 'cumulative_wip_limit', 'comments',
                                                                                                                                                                                                           'ccr_group__ccr_group_id', 'ccr_group__ccr_group_code', 'ccr_group__ccr_group_name', 'plant__plant_id', 'plant__plant_code', 'plant__plant_name', 'dept__dept_id', 'dept__dept_code', 'dept__dept_name','ccr_id','is_active',
                                                                                                                                                                                                           'is_approved','approver_id','approver_name','approved_on')
            for task in tasks:
                row =   {
                            'tcmId': task['id'],  
                            'ccd': task['ccr_code'],
                            'cnm': task['ccr_name'],
                            'cpd': task['capacity_per_day'],
                            'whpd': task['working_hrs_per_day'],
                            'sh': task['scheduling_horizon'],
                            'fh': task['fol_horizon'],
                            'rb': task['residual_buffer'],
                            'a1': task['ccr_attr1'],
                            'a2': task['ccr_attr2'],
                            'a3': task['ccr_attr3'],
                            'a4': task['ccr_attr4'],
                            'a5': task['ccr_attr5'],
                            'a6': task['ccr_attr6'],
                            'a7': task['ccr_attr7'],
                            'a8': task['ccr_attr8'],
                            'a9': task['ccr_attr9'],
                            'a10': task['ccr_attr10'],
                            'cwl' : task['cumulative_wip_limit'],
                            'cgid': task['ccr_group__ccr_group_id'],
                            'cgcd': task['ccr_group__ccr_group_code'],
                            'cgnm': task['ccr_group__ccr_group_name'],
                            'plid': task['plant__plant_id'],
                            'plcd': task['plant__plant_code'],
                            'plnm': task['plant__plant_name'],
                            'dpid': task['dept__dept_id'],
                            'dpcd': task['dept__dept_code'],
                            'dpnm': task['dept__dept_name'],
                            'cm': task['comments'],
                            'ia': task['is_approved'],
                            'aid': task['approver_id'],
                            'anm': task['approver_name'],
                            'aon': task['approved_on'],
                            'tid': task['task_instance__task_id'],
                            'ti_id': task['task_instance__id'],
                            'mmid': task['task_instance__master_mapper_id'],
                            'cid': task['ccr_id'],
                            'iv': task['is_active'],
                        }
                response_data.append(row)
            logger.info("Response data created")

            return api_response(data = response_data, msg="CCR Task data fetched successfully", status_code=status.HTTP_200_OK)

        except Exception as ex:
            logger.error(f"Exception occurred in GetCCRTaskByIdView: {str(ex)}")
            return api_response(error=f"Object does not exist: {str(ex)}", status_code=status.HTTP_400_BAD_REQUEST)

class AddCCRMasterView(APIView):
    @swagger_auto_schema(
        operation_description="Add CCRs to ccr master",
        request_body=openapi.Schema(
            type=openapi.TYPE_ARRAY,
            items=openapi.Schema(
                type=openapi.TYPE_OBJECT,
                properties={
                    'tid': openapi.Schema(type=openapi.TYPE_STRING, description='Task Id'),#requesterId_datetime
                    'ti_id': openapi.Schema(type=openapi.TYPE_INTEGER, description='Task Instance Id'), # 1 , 2...
                    'uid': openapi.Schema(type=openapi.TYPE_STRING, description='User Id'),
                    'unm': openapi.Schema(type=openapi.TYPE_STRING, description='User name'),
                    'mmid': openapi.Schema(type=openapi.TYPE_INTEGER, description='Master mapper Id'), # 1 for Buffer Master
                    'ccrData':  openapi.Schema(
                        type=openapi.TYPE_ARRAY,
                        items=openapi.Schema(
                            type=openapi.TYPE_OBJECT,
                            properties={
                                'tcmId': openapi.Schema(type=openapi.TYPE_INTEGER, description='CCR Master Task Id'),
                                'ccd': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Code'),
                                'cnm': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Name'),
                                'cpd': openapi.Schema(type=openapi.TYPE_INTEGER, description='Capacity Per day'),
                                'whpd': openapi.Schema(type=openapi.TYPE_INTEGER, description='Working hrs per day'),
                                'sh': openapi.Schema(type=openapi.TYPE_INTEGER, description='Scheduling Horizon'),
                                'fh': openapi.Schema(type=openapi.TYPE_INTEGER, description='FOL Horizon'),
                                'rb': openapi.Schema(type=openapi.TYPE_NUMBER, description='Residual Buffer'),
                                'a1': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Attr 1'),
                                'a2': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Attr 2'),
                                'a3': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Attr 3'),
                                'a4': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Attr 4'),
                                'a5': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Attr 5'),
                                'a6': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Attr 6'),
                                'a7': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Attr 7'),
                                'a8': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Attr 8'),
                                'a9': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Attr 9'),
                                'a10': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Attr 10'),
                                'cgid': openapi.Schema(type=openapi.TYPE_INTEGER, description='CCR Group Id'),
                                'plid': openapi.Schema(type=openapi.TYPE_INTEGER, description='Plant Id'),
                                'dpid': openapi.Schema(type=openapi.TYPE_INTEGER, description='Department Id'),
                                'cwl' : openapi.Schema(type=openapi.TYPE_INTEGER, description='Cumulative WIP Limit'),
                                'ia': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is Approved'),
                                'cid': openapi.Schema(type=openapi.TYPE_INTEGER, description='CCR Id'),
                                'iv': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is Valid'), # Active / Inactive
                                'cm': openapi.Schema(type=openapi.TYPE_STRING, description='Comment if any task is rejected')
                            },
                            required=['tcmId', 'ccd','cnm','cpd','whpd','sh','fh','rb','a1','a2','a3','a4','a5','a6','a7','a8','a9','a10','cgid','plid','dpid','cwl','ia','cid','iv','cm']
                        )
                    )
                },
                required=['mid','uid', 'unm','mmid','ccrData']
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
            logger.info("Add CCR to Master Processing started")
            # update task intance   /  task ccr master /  ccr master

            #get current datetime
            date_time = datetime.now()

            # read data sent in parameters
            for data in request.data:
                task_id = data.get('tid')
                task_instance_id = data.get('ti_id')
                user_id = data.get('uid')
                user_name = data.get('unm')
                master_mapper_id = data.get('mmid')
                ccrs_to_be_added = data.get('ccrData', [])
            logger.info('Read parameters for API')

            task_action_status_instances = TaskActionStatusMaster.objects.all()
            logger.info('Fetched task_action_status_instances from TaskActionStatusMaster')

            task_action_status_instance_Approved = task_action_status_instances.filter(task_status_desc = 'Approved').first() #3
            task_action_status_instance_Rejected = task_action_status_instances.filter(task_status_desc = 'Rejected').first() #4
            task_action_status_instance_Partially_Approved = task_action_status_instances.filter(task_status_desc = 'Partially Approved').first() #2
            logger.info('fetched action status instance for action Approved, Rejected and Partially Approved')

            ccr_master_tasks = TaskCCRMaster.objects.filter(task_instance_id = task_instance_id)
            logger.info('Fetched CCR master task instance')
           
            #update CCRMaster # no need to send ccr data
            # get ccr data from ccr task table and insert into ccr master
            max_ccr_id =  CCRMaster.objects.order_by('ccr_id').last().ccr_id
            logger.info('Fetched max ccr id from CCR Master')

            # set new buffer id
            if max_ccr_id:
                new_ccr_id = max_ccr_id + 1
            else:
                new_ccr_id = 1

            ccr_group_instances = CCRGroupMaster.objects.filter(is_valid = True)
            logger.info('Fetched all valid CCR Group instances')
            plant_instances = PlantMaster.objects.filter(is_valid = True)
            logger.info('Fetched all valid Plant instances')
            dept_instances = DeptMaster.objects.filter(is_valid = True)
            logger.info('Fetched all valid Department instances')
            
            ccrs_to_create = []
            ccrs_to_update = []
            ccr_master_task_to_update = []
            for ccr in ccrs_to_be_added:
                ccr_master_task = ccr_master_tasks.filter(id = ccr['tcmId']).first()
                ccr_master_task.approver_id = user_id
                ccr_master_task.approver_name =  user_name
                ccr_master_task.approved_on = date_time
                ccr_master_task.comments = ccr['cm']
                if ccr['ia'] is True:
                    if ccr['cid'] is None:
                        ccr_group_instance = ccr_group_instances.filter(ccr_group_id = ccr['cgid']).first()
                        plant_instance = plant_instances.filter(plant_id = ccr['plid']).first()
                        dept_instance = dept_instances.filter(dept_id = ccr['dpid']).first()
                        ccrs_to_create.append(
                                        CCRMaster(
                                            ccr_id = new_ccr_id,
                                            ccr_code = ccr['ccd'],
                                            ccr_name = ccr['cnm'],
                                            capacity_per_day = ccr['cpd'],
                                            working_hours_per_day = ccr['whpd'],
                                            schedule_horizon = ccr['sh'],
                                            fol_horizon = ccr['fh'],
                                            residual_buffer = ccr['rb'],
                                            ccr_attr1 = ccr['a1'],
                                            ccr_attr2 = ccr['a2'],
                                            ccr_attr3 = ccr['a3'],
                                            ccr_attr4 = ccr['a4'],
                                            ccr_attr5 = ccr['a5'],
                                            ccr_attr6 = ccr['a6'],
                                            ccr_attr7 = ccr['a7'],
                                            ccr_attr8 = ccr['a8'],
                                            ccr_attr9 = ccr['a9'],
                                            ccr_attr10 = ccr['a10'],
                                            is_valid = True,
                                            ccr_group = ccr_group_instance,
                                            plant = plant_instance,
                                            dept = dept_instance,
                                            cumulative_wip_limit = ccr['cwl']
                                        )
                                )
                        new_ccr_id += 1
                    else:
                        ccr_instance = CCRMaster.objects.filter(ccr_id = ccr['cid']).first()
                        ccr_instance.is_valid = ccr['iv']
                        ccrs_to_update.append(ccr_instance)

                    ccr_master_task.is_approved = True
                    ccr_master_task.status = task_action_status_instance_Approved
                else:
                    ccr_master_task.is_approved = False
                    ccr_master_task.status = task_action_status_instance_Rejected

                ccr_master_task_to_update.append(ccr_master_task)

            fields_to_update_ccr_tasks = {  'is_approved',
                                            'approver_id',
                                            'approver_name',
                                            'status',
                                            'approved_on',
                                            'comments'
                                        }

            logger.info('collected new buffers to be added')

            #update task Instance
            task_instances = TaskInstances.objects.filter(task_id = task_id, id = task_instance_id, master_mapper_id = master_mapper_id)
            for task in task_instances:
                if len(ccrs_to_create) == len(ccrs_to_be_added):
                    task.task_status = task_action_status_instance_Approved
                elif len(ccrs_to_create) == 0:
                    task.task_status = task_action_status_instance_Rejected
                else:
                    task.task_status = task_action_status_instance_Partially_Approved           

            logger.info('Fetched task instance to be updated and assigned task status')

            with transaction.atomic():
                TaskInstances.objects.bulk_update(task_instances, ['task_status'])
                TaskCCRMaster.objects.bulk_update(ccr_master_task_to_update, fields_to_update_ccr_tasks)
                if len(ccrs_to_create) > 0:
                    CCRMaster.objects.bulk_create(ccrs_to_create)
                if len(ccrs_to_update) > 0:
                    CCRMaster.objects.bulk_update(ccrs_to_update,['is_valid'])
            logger.info('Added ccrs to ccr master')

            return api_response(msg='CCR(s) added successfully', status_code=status.HTTP_200_OK)
           
        except Exception as ex:
            logger.error(f"Exception occurred in AddCCRMasterView: {str(ex)}")
            return api_response(error=f"Exception occurred in AddCCRMasterView : {str(ex)}", status_code=status.HTTP_400_BAD_REQUEST)


class SaveCCRMasterDraftView(APIView):
    @swagger_auto_schema(
        operation_description="Save CCR Master  draft for Master Mgmt UI",
        request_body=openapi.Schema(
            type=openapi.TYPE_ARRAY,
            items=openapi.Schema(
                type=openapi.TYPE_OBJECT,
                properties={
                    'mid': openapi.Schema(type=openapi.TYPE_INTEGER, description='Master Id'), #502
                    'unm': openapi.Schema(type=openapi.TYPE_STRING, description='User name'),
                    'uid': openapi.Schema(type=openapi.TYPE_STRING, description='User Id'),
                    'at': openapi.Schema(type=openapi.TYPE_STRING, description='Action Type'), # Add /Modify
                    'ccrData':  openapi.Schema(
                        type=openapi.TYPE_ARRAY,
                        items=openapi.Schema(
                            type=openapi.TYPE_OBJECT,
                            properties={
                                'ccd': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Code'),
                                'cnm': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Name'),
                                'cpd': openapi.Schema(type=openapi.TYPE_INTEGER, description='Capacity Per day'),
                                'whpd': openapi.Schema(type=openapi.TYPE_NUMBER, description='Working hrs per day'),
                                'sh': openapi.Schema(type=openapi.TYPE_INTEGER, description='Scheduling Horizon'),
                                'fh': openapi.Schema(type=openapi.TYPE_INTEGER, description='FOL Horizon'),
                                'rb': openapi.Schema(type=openapi.TYPE_NUMBER, description='Residual Buffer'),
                                'a1': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Attr 1'),
                                'a2': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Attr 2'),
                                'a3': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Attr 3'),
                                'a4': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Attr 4'),
                                'a5': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Attr 5'),
                                'a6': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Attr 6'),
                                'a7': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Attr 7'),
                                'a8': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Attr 8'),
                                'a9': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Attr 9'),
                                'a10': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Attr 10'),
                                'cgid': openapi.Schema(type=openapi.TYPE_INTEGER, description='CCR Group Id'),
                                'plid': openapi.Schema(type=openapi.TYPE_INTEGER, description='Plant Id'),
                                'dpid': openapi.Schema(type=openapi.TYPE_INTEGER, description='Department Id'),
                                'cwl' : openapi.Schema(type=openapi.TYPE_INTEGER, description='Cumulative WIP Limit'),
                                'err' : openapi.Schema(type=openapi.TYPE_STRING, description='Error'),
                                'cid' : openapi.Schema(type=openapi.TYPE_INTEGER, description='CCR Id'),
                                'iv' : openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is Active'),
                            },
                            required=['ccd','cnm','cpd','whpd','sh','fh','rb','a1','a2','a3','a4','a5','a6','a7','a8','a9','a10','cgid','plid','dpid','cwl','cid','iv']
                        )
                    )
                },
                required=['mid', 'unm', 'uid', 'at', 'ccrData']
            )
        ),
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )

    def put(self, request):
        try:
            # read data sent in parameters
            for data in request.data:
                user_name = data.get('unm')
                user_id = data.get('uid')
                param_master_id = data.get('mid')
                action_type = data.get('at') 
                ccrs_to_be_added = data.get('ccrData', [])
            logger.info('Read parameters for API')
         
            # read MDM confog data
            master_mapper_data = MasterMapper.objects.filter(is_valid = True, master_id = param_master_id).values('id','master_name','display_name').first()
            # master_mapper_id = master_mapper_data['id']
            logger.info('Fetched Master Mapper data')

            # get master mapper instance
            master_mapper_instance = MasterMapper.objects.filter(is_valid = True, master_id = param_master_id)[0]
            logger.info('Fetched Master Mapper instance')

            #get current date time
            date_time = datetime.now().strftime("%Y%m%d%H%M%S")
            new_draft_id = user_id +'_'+ date_time
            logger.info('Current date time is assigned to a variable')

            #get action type instance
            action_type_instance = TaskActionTypeMaster.objects.filter(action_type_desc = action_type)[0]
            logger.info('Fetched action type instance')

            ccr_group_instances = CCRGroupMaster.objects.filter(is_valid = True)
            logger.info('Fetched all valid CCR Group instances')
            plant_instances = PlantMaster.objects.filter(is_valid = True)
            logger.info('Fetched all valid Plant instances')
            dept_instances = DeptMaster.objects.filter(is_valid = True)
            logger.info('Fetched all valid Department instances')

            with transaction.atomic():
                    DraftInstances.objects.create(
                                                    draft_id= new_draft_id,
                                                    action_type=action_type_instance,
                                                    user_name= user_name,
                                                    user_id= user_id,
                                                    created_on = datetime.now(),
                                                    last_modified_on=datetime.now(),
                                                    search_keys = master_mapper_data['display_name'],
                                                    master_mapper = master_mapper_instance
                                                    )
                    #create draft buffer data instances
                    new_row_id = 1
                    ccr_draft_data_instances = []
                    for ccr in ccrs_to_be_added:
                        ccr_instance = None
                        if ccr['cid'] is not None:
                            ccr_instance = CCRMaster.objects.filter(ccr_id = ccr['cid']).first()
                        ccr_group_instance = ccr_group_instances.filter(ccr_group_id = ccr['cgid']).first()
                        plant_instance = plant_instances.filter(plant_id = ccr['plid']).first()
                        dept_instance = dept_instances.filter(dept_id = ccr['dpid']).first()
                        ccr_draft_data_instance = CCRMasterDraft(
                                                    row_id=new_row_id,
                                                    ccr_code = ccr['ccd'],
                                                    ccr_name = ccr['cnm'],
                                                    capacity_per_day = ccr['cpd'],
                                                    working_hrs_per_day = ccr['whpd'],
                                                    scheduling_horizon = ccr['sh'],
                                                    fol_horizon = ccr['fh'],
                                                    residual_buffer = ccr['rb'],
                                                    ccr_attr1 = ccr['a1'],
                                                    ccr_attr2 = ccr['a2'],
                                                    ccr_attr3 = ccr['a3'],
                                                    ccr_attr4 = ccr['a4'],
                                                    ccr_attr5 = ccr['a5'],
                                                    ccr_attr6 = ccr['a6'],
                                                    ccr_attr7 = ccr['a7'],
                                                    ccr_attr8 = ccr['a8'],
                                                    ccr_attr9 = ccr['a9'],
                                                    ccr_attr10 = ccr['a10'],
                                                    ccr_group = ccr_group_instance,
                                                    plant = plant_instance,
                                                    dept = dept_instance,
                                                    cumulative_wip_limit = ccr['cwl'],
                                                    draft_instance_id = new_draft_id,
                                                    error = ccr['err'],
                                                    ccr = ccr_instance,
                                                    is_active= ccr['iv'],
                                                )
                        ccr_draft_data_instances.append(ccr_draft_data_instance)
                        new_row_id +=1
                    CCRMasterDraft.objects.bulk_create(ccr_draft_data_instances)
            logger.info('Draft instance and ccr data draft created')

            return api_response(msg='CCR Draft saved successfully', status_code=status.HTTP_200_OK)

        except Exception as e:
            logger.error(f"Exception occurred SaveCCRMasterDraftView: {str(e)}")
            return api_response(error=str(e), status_code=status.HTTP_400_BAD_REQUEST)

class GetCCRDraftDataView(APIView):
    pagination = CustomPagination
    @swagger_auto_schema(
        operation_description="Get CCR Draft data for Master Management UI",
        manual_parameters=[
            openapi.Parameter('did', openapi.IN_QUERY, description="Draft Id", type=openapi.TYPE_STRING),
            openapi.Parameter('mid', openapi.IN_QUERY, description="Master Id", type=openapi.TYPE_INTEGER) #2
        ],
         responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No data Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )

    def get(self, request):
        try:
            logger.info("Get CCR draft data for Master Management UI started")    
            ccr_draft_id =  request.GET.get('did')

            #get buffer draft data
            ccr_draft_data = CCRMasterDraft.objects.filter(draft_instance_id=ccr_draft_id).prefetch_related('ccr_group').values(
                'row_id', 'ccr_code', 'ccr_name', 'capacity_per_day', 'working_hrs_per_day', 'scheduling_horizon', 'fol_horizon', 'residual_buffer', 
                'ccr_attr1', 'ccr_attr2','ccr_attr3','ccr_attr4','ccr_attr5','ccr_attr6','ccr_attr7','ccr_attr8','ccr_attr9','ccr_attr10','cumulative_wip_limit',
                'ccr_group__ccr_group_id','ccr_group__ccr_group_code','ccr_group__ccr_group_name','plant__plant_id','plant__plant_code','plant__plant_name',
                'dept__dept_id','dept__dept_code','dept__dept_name','draft_instance_id', 'error','ccr_id','is_active')
            logger.info('Fetched buffer draft data')

            #create response data
            response_data = []
            for ccr in ccr_draft_data:
                row =   {  
                            'rid': ccr['row_id'],
                            'ccd': ccr['ccr_code'],
                            'cnm': ccr['ccr_name'],
                            'cpd': ccr['capacity_per_day'],
                            'whpd': ccr['working_hrs_per_day'],
                            'sh': ccr['scheduling_horizon'],
                            'fh': ccr['fol_horizon'],
                            'rb': ccr['residual_buffer'],
                            'a1': ccr['ccr_attr1'],
                            'a2': ccr['ccr_attr2'],
                            'a3': ccr['ccr_attr3'],
                            'a4': ccr['ccr_attr4'],
                            'a5': ccr['ccr_attr5'],
                            'a6': ccr['ccr_attr6'],
                            'a7': ccr['ccr_attr7'],
                            'a8': ccr['ccr_attr8'],
                            'a9': ccr['ccr_attr9'],
                            'a10': ccr['ccr_attr10'],
                            'cwl': ccr['cumulative_wip_limit'],
                            'cgid': ccr['ccr_group__ccr_group_id'],
                            'cgcd': ccr['ccr_group__ccr_group_code'],
                            'cgnm': ccr['ccr_group__ccr_group_name'],
                            'pl': ccr['plant__plant_id'],
                            'plcd': ccr['plant__plant_code'],
                            'plnm': ccr['plant__plant_name'],
                            'dp': ccr['dept__dept_id'],
                            'dpcd': ccr['dept__dept_code'],
                            'dpnm': ccr['dept__dept_name'],
                            'did': ccr['draft_instance_id'],
                            'err': ccr['error'],
                            'cid': ccr['ccr_id'],
                            'iv': ccr['is_active']
                        }
                response_data.append(row)
            logger.info("Response data created")

            paginator = CustomPagination()
            paginated_response_data = paginator.paginate_queryset(response_data, request)

            return paginator.get_paginated_response(paginated_response_data, msg="CCR draft data fetched successfully", status_code=status.HTTP_200_OK)

        except Exception as ex:
            logger.error(f"Exception occurred in GetCCRDraftDataView: {str(ex)}")
            return api_response(error=f"Object does not exist: {str(ex)}", status_code=status.HTTP_400_BAD_REQUEST)

class UpdateCCRMasterDraftView(APIView):
    @swagger_auto_schema(
        operation_description="Update CCR Master Draft for Master Mgmt UI",
        request_body=openapi.Schema(
            type=openapi.TYPE_ARRAY,
            items=openapi.Schema(
                type=openapi.TYPE_OBJECT,
                properties={
                    'did': openapi.Schema(type=openapi.TYPE_STRING, description='Draft Instance Id'), #502
                    'ccrData':  openapi.Schema(
                        type=openapi.TYPE_ARRAY,
                        items=openapi.Schema(
                            type=openapi.TYPE_OBJECT,
                            properties={
                                'rid': openapi.Schema(type=openapi.TYPE_STRING, description='row id of particular instance'),
                                'ccd': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Code'),
                                'cnm': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Name'),
                                'cpd': openapi.Schema(type=openapi.TYPE_INTEGER, description='Capacity Per day'),
                                'whpd': openapi.Schema(type=openapi.TYPE_NUMBER, description='Working hrs per day'),
                                'sh': openapi.Schema(type=openapi.TYPE_INTEGER, description='Scheduling Horizon'),
                                'fh': openapi.Schema(type=openapi.TYPE_INTEGER, description='FOL Horizon'),
                                'rb': openapi.Schema(type=openapi.TYPE_NUMBER, description='Residual Buffer'),
                                'a1': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Attr 1'),
                                'a2': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Attr 2'),
                                'a3': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Attr 3'),
                                'a4': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Attr 4'),
                                'a5': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Attr 5'),
                                'a6': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Attr 6'),
                                'a7': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Attr 7'),
                                'a8': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Attr 8'),
                                'a9': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Attr 9'),
                                'a10': openapi.Schema(type=openapi.TYPE_STRING, description='CCR Attr 10'),
                                'cgid': openapi.Schema(type=openapi.TYPE_INTEGER, description='CCR Group Id'),
                                'plid': openapi.Schema(type=openapi.TYPE_INTEGER, description='Plant Id'),
                                'dpid': openapi.Schema(type=openapi.TYPE_INTEGER, description='Department Id'),
                                'cwl' : openapi.Schema(type=openapi.TYPE_INTEGER, description='Cumulative WIP Limit'),
                                'err' : openapi.Schema(type=openapi.TYPE_STRING, description='Error'),
                                'cid' : openapi.Schema(type=openapi.TYPE_INTEGER, description='CCR Id'),
                                'iv' : openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is Valid/ Is Active'),

                            },
                            required=['rid','ccd','cnm','cpd','whpd','sh','fh','rb','a1','a2','a3','a4','a5','a6','a7','a8','a9','a10','cgid','plid','dpid','cwl','err','cid','iv']
                        )
                    )
                },
                required=['did', 'ccrData']
            )
        ),
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )        
    
    def put(self, request):
        try:
            # this api will update buffer draft saved
            # read data sent in parameters
            for data in request.data:
                draft_instance_id = data.get('did')
                ccrs_to_be_updated = data.get('ccrData', [])
            logger.info('Read parameters for API')
         
            draft_instance_to_update =[]
            draft_instance = DraftInstances.objects.filter(draft_id=draft_instance_id).first()
            logger.info('Fetched draft instance to be updated')
            draft_instance.last_modified_on = datetime.now()
            draft_instance_to_update.append(draft_instance)

            ccr_group_instances = CCRGroupMaster.objects.filter(is_valid = True)
            logger.info('Fetched all valid CCR Group instances')
            plant_instances = PlantMaster.objects.filter(is_valid = True)
            logger.info('Fetched all valid Plant instances')
            dept_instances = DeptMaster.objects.filter(is_valid = True)
            logger.info('Fetched all valid Department instances')
            ccr_draft_data_instances = CCRMasterDraft.objects.filter(draft_instance_id=draft_instance_id)
            logger.info('Fetched ccr draft data instances to be updated')

            ccr_draft_instances_to_update = []
            for ccr in ccrs_to_be_updated:
                ccr_instance = None
                if ccr['cid'] is not None:
                    ccr_instance = CCRMaster.objects.filter(ccr_id = ccr['cid']).first()
                ccr_draft_instance = ccr_draft_data_instances.filter(row_id=ccr['rid']).first()
                ccr_group_instance = ccr_group_instances.filter(ccr_group_id=ccr['cgid']).first()
                plant_instance = plant_instances.filter(plant_id=ccr['plid']).first()
                dept_instance = dept_instances.filter(dept_id=ccr['dpid']).first()
                ccr_draft_instance.ccr_code = ccr['ccd']
                ccr_draft_instance.ccr_name = ccr['cnm']
                ccr_draft_instance.capacity_per_day = ccr['cpd']
                ccr_draft_instance.working_hrs_per_day = ccr['whpd']
                ccr_draft_instance.scheduling_horizon = ccr['sh']
                ccr_draft_instance.fol_horizon = ccr['fh']
                ccr_draft_instance.residual_buffer = ccr['rb']
                ccr_draft_instance.ccr_attr1 = ccr['a1']
                ccr_draft_instance.ccr_attr2 = ccr['a2']
                ccr_draft_instance.ccr_attr3 = ccr['a3']
                ccr_draft_instance.ccr_attr4 = ccr['a4']
                ccr_draft_instance.ccr_attr5 = ccr['a5']
                ccr_draft_instance.ccr_attr6 = ccr['a6']
                ccr_draft_instance.ccr_attr7 = ccr['a7']
                ccr_draft_instance.ccr_attr8 = ccr['a8']
                ccr_draft_instance.ccr_attr9 = ccr['a9']
                ccr_draft_instance.ccr_attr10 = ccr['a10']
                ccr_draft_instance.ccr_group = ccr_group_instance
                ccr_draft_instance.plant = plant_instance
                ccr_draft_instance.dept = dept_instance
                ccr_draft_instance.cumulative_wip_limit = ccr['cwl']
                ccr_draft_instance.error = ccr['err']
                ccr_draft_instance.ccr = ccr_instance
                ccr_draft_instance.is_active = ccr['iv']
                ccr_draft_instances_to_update.append(ccr_draft_instance)

            fields_to_update_ccr_draft = {'ccr_code',
                                          'ccr_name',
                                          'capacity_per_day',
                                          'working_hrs_per_day',
                                          'scheduling_horizon',
                                          'fol_horizon',
                                          'residual_buffer',
                                          'ccr_attr1',
                                          'ccr_attr2',
                                          'ccr_attr3',
                                          'ccr_attr4',
                                          'ccr_attr5',
                                          'ccr_attr6',
                                          'ccr_attr7',
                                          'ccr_attr8',
                                          'ccr_attr9',
                                          'ccr_attr10',
                                          'ccr_group_id',
                                          'plant_id',
                                          'dept_id',
                                          'cumulative_wip_limit',
                                          'error',
                                          'ccr_id',
                                          'is_active'}
            with transaction.atomic():
                DraftInstances.objects.bulk_update(draft_instance_to_update, ['last_modified_on'])
                CCRMasterDraft.objects.bulk_update(ccr_draft_instances_to_update, fields_to_update_ccr_draft)
                logger.info('Updated draft instance and ccr draft data')

            return api_response(msg='CCR master draft updated successfully', status_code=status.HTTP_200_OK)

        except Exception as e:
            logger.error(f"Exception occurred UpdateCCRMasterDraftView: {str(e)}")
            return api_response(error=str(e), status_code=status.HTTP_400_BAD_REQUEST)

class CloseTypeMasterView(APIView):
    @swagger_auto_schema(
        operation_description="Get records from CloseTypeMaster table",
        responses={
            200: openapi.Response(description="Successfully fetched all records"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )

    def get(self, request):
        try:
            close_type_data = CloseTypeMaster.objects.filter(is_valid = True).values()
            if close_type_data:
                logger.info("Fetched close type data from close type master")
                return api_response(data=close_type_data, msg="close type master data fetched successfully", status_code=status.HTTP_200_OK)
            else:
                return api_response(msg="No records found", status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f"Exception occurred at close type master: {str(e)}")
            return api_response(error=str(e), status_code=status.HTTP_400_BAD_REQUEST)

class GetPoogiReasonMasterForMasterMgmtView(APIView):
    @swagger_auto_schema(
        operation_description="Get Poogi Reason Master data for Master Mgmt UI",
         manual_parameters=[
            openapi.Parameter('masterId', openapi.IN_QUERY, description="Master Id", type=openapi.TYPE_INTEGER), #503
        ],
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )

    def put(self, request):
        try:
            param_master_id = request.GET.get('masterId')
            logger.info('Read master id sent in parameter')
        
            filter_data = request.data
            logger.info('Fetched Filter data')
             #read MDM confog data
            master_mapper_data = MasterMapper.objects.filter(is_valid = True, master_id = param_master_id).values('id')
            master_mapper_id = master_mapper_data[0]['id']
            logger.info('Fetched Master Mapper Id')

            #read MDM confog data
            mdm_config_data = MDMConfiguration.objects.filter(is_valid = True, master_mapper_id = master_mapper_id).values('col_code','table_field')
            logger.info('Fetched MDM Config data')
           
            poogi_major_reason_data = POOGIMajorReason.objects.filter(is_valid = True).prefetch_related('plant').annotate(plcd= F('plant__plant_code'),plnm=F('plant__plant_name')).values('major_reason_id','major_reason_code','major_reason_desc','plant_id','plcd','plnm')
            logger.info('Fetched Poogi Major reasons')

            poogi_minor_reason_data = POOGIMinorReason.objects.filter(is_valid = True).values('minor_reason_id','minor_reason_code','minor_reason_desc','major_reason_id')
            logger.info('Fetched poogi minor reasons')

            filtered_poogi_minor_reason_data = filter_poogi_reason_data_by_params_master_mgmt(poogi_minor_reason_data, filter_data)
            logger.info('Fetched filtered poogi reason data')

            filtered_poogi_major_reason_data = filter_poogi_reason_data_by_params_master_mgmt(poogi_major_reason_data, filter_data)
            logger.info('Fetched filtered poogi reason data')

            filtered_poogi_reason_data = []
            for majReason in filtered_poogi_major_reason_data:
                majId = majReason['major_reason_id']
                minor_reasons = [item for item in filtered_poogi_minor_reason_data if item['major_reason_id'] == majId]
                if 0 < len(minor_reasons):
                    majReason['minData']= minor_reasons
                    filtered_poogi_reason_data.append(majReason)

            # map table fields and get data according to col_code for each field 
            field_to_code_mapping = {entry['table_field']: entry['col_code'] for entry in mdm_config_data}
            col_code_wise_reason_data = []
            for reason_entry in filtered_poogi_reason_data:
                new_entry = {}
                for key, value in reason_entry.items():
                    # If the key matches a table_field, replace it with col_code
                    new_key = field_to_code_mapping.get(key, key)
                    new_entry[new_key] = value
                    col_code_wise_min_reason_data = []
                    new_min_entry = {}
                    if 'minData' == key:
                        for dict in value:
                            for key, value in dict.items():
                            # If the key matches a table_field, replace it with col_code
                                new_min_key = field_to_code_mapping.get(key, key)
                                new_min_entry[new_min_key] = value
                                col_code_wise_min_reason_data.append(new_min_entry)
                    new_entry['minData'] = col_code_wise_min_reason_data
                col_code_wise_reason_data.append(new_entry)
            logger.info("created a poogi reason data collection based on column code")

            return api_response(col_code_wise_reason_data, msg="Master Poogi Reason data fetched successfully", status_code=status.HTTP_200_OK)         

        except Exception as e:
            logger.error(f"Exception occurred GetPoogiReasonMasterForMasterMgmtView: {str(e)}")
            return api_response(error=str(e), status_code=status.HTTP_400_BAD_REQUEST)

def filter_poogi_reason_data_by_params_master_mgmt(queryset, filters):
          
    poogi_reason_filters = {
        'major_reason_code': filters.get('majcd', {}),
        'major_reason_desc': filters.get('majdsc', {}),
        'minor_reason_code': filters.get('mincd', {}),
        'minor_reason_desc': filters.get('mindsc', {}),
        'plnm': filters.get('plnm', {})
    }
    if poogi_reason_filters:
        return filter_data_by_params(queryset, poogi_reason_filters)
    else:
        return queryset

class SavePoogiReasonMasterTaskView(APIView):
    @swagger_auto_schema(
        operation_description="Save Poogi Reason master task for Master Mgmt UI",
        request_body=openapi.Schema(
            type=openapi.TYPE_OBJECT,
            properties= {             
                'mid': openapi.Schema(type=openapi.TYPE_INTEGER, description='Master Id'),# 503
                'unm': openapi.Schema(type=openapi.TYPE_STRING, description='User name'),
                'uid': openapi.Schema(type=openapi.TYPE_STRING, description='User id'),
                'reasonData':  openapi.Schema(
                    type=openapi.TYPE_ARRAY,
                    items=openapi.Schema(
                        type=openapi.TYPE_OBJECT,
                        properties={
                            'majcd': openapi.Schema(type=openapi.TYPE_STRING, description='Major Reason Code'),
                            'majdsc': openapi.Schema(type=openapi.TYPE_STRING, description='Major Reason Description'),
                            'pl': openapi.Schema(type=openapi.TYPE_INTEGER, description='Plant Id'),
                            'ie': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is existing major reason'),
                            'id': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is Deleted'),
                            'iu': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is Updated'),
                            'majid': openapi.Schema(type=openapi.TYPE_INTEGER, description='Major Reason Id'),
                            'minData':  openapi.Schema(
                                type=openapi.TYPE_ARRAY,
                                items=openapi.Schema(type=openapi.TYPE_OBJECT,
                                    properties={
                                        'mincd': openapi.Schema(type=openapi.TYPE_STRING, description='Minor Reason Code'),
                                        'mindsc': openapi.Schema(type=openapi.TYPE_STRING, description='Minor Reason Description'),
                                        'id': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is Deleted'),
                                        'iu': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is Updated'),
                                        'minid': openapi.Schema(type=openapi.TYPE_INTEGER, description='Minor Reason Id'),
                                    },
                                    required=['mincd', 'mindsc', 'id', 'iu','minid']
                                )
                            )
                        },
                        required=['majcd', 'majdsc', 'pl', 'ie','id', 'iu', 'majid','minData']
                    )
                )
            },
            required=['mid', 'unm', 'uid', 'reasonData']

        ),
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )

    def put(self, request):
        try:
            # this api will save data in TaskInstances and TaskPoogiMajorReason and TaskPoogiMinorReason model
            # read data sent in parameters
            user_id = request.data.get('uid')
            user_name = request.data.get('unm')
            param_master_id = request.data.get('mid') #503
            reasons_to_be_added = request.data.get('reasonData', [])
            approvers = request.data.get('all_users')
            logger.info('Read parameters for API')

            #get comma separated approver id list from approvers
            approver_id_list = ','.join(str(approver['id']) for approver in approvers)

            # get master mapper instance
            master_mapper_instance = MasterMapper.objects.filter(is_valid = True, master_id = param_master_id).first()
            logger.info('Fetched Master Mapper instance')

            #get task status instance
            task_status_instance = TaskActionStatusMaster.objects.filter(task_status_desc = 'Pending').first()
            logger.info('Fetched Task Status instance')
            
            #get current date time
            date_time = datetime.now().strftime("%Y%m%d%H%M%S")
            new_task_id = user_id +'_'+ date_time
            logger.info('current date time is assigned to a variable')

            #get action type instance
            action_type_instance = TaskActionTypeMaster.objects.filter(action_type_desc='Add').first()
            logger.info('Fetched action type instance')

            plant_instances = PlantMaster.objects.filter(is_valid = True)
            logger.info('Fetched all valid plant instances')

            #create task buffer data instances
            with transaction.atomic():
                    TaskInstances.objects.create(
                        task_id=new_task_id,
                        created_on=datetime.now(),
                        task_name='Add - Poogi Reason Master',
                        approver_ids=approver_id_list,
                        requester_id=user_id,
                        requester_name=user_name,
                        task_status=task_status_instance,
                        master_mapper=master_mapper_instance,
                        action_type=action_type_instance
                    )
                    logger.info('Task Instance created')
                    new_task_instance = TaskInstances.objects.filter(task_id = new_task_id).first()
                    logger.info('Fetched new Task Instance')                    

                    for major_reason in reasons_to_be_added:                    
                        plant_instance = plant_instances.filter(plant_id = major_reason['pl']).first()
                        major_instance = None
                        if major_reason['ie'] or major_reason['id'] or major_reason['iu']:
                            major_instance = POOGIMajorReason.objects.filter(is_valid = True, major_reason_id = major_reason['majid']).first()
                        TaskPoogiMajorReason.objects.create(
                                                    task_instance = new_task_instance,
                                                    major_reason_code = major_reason['majcd'],
                                                    major_reason_desc = major_reason['majdsc'],
                                                    plant = plant_instance,
                                                    is_existing = major_reason['ie'],
                                                    is_deleted = major_reason['id'],
                                                    is_updated = major_reason['iu'],
                                                    major = major_instance,
                                                    status = task_status_instance,
                                                    comments = None,
                                                    approver_id = None,
                                                    approver_name = None,
                                                    is_approved = False,
                                                    approved_on = None
                                                )
                        new_major_reason_task_instance = TaskPoogiMajorReason.objects.order_by('id').last()
                        poogi_minor_reason_task_instances = []
                        for minor_reason in major_reason['minData']:
                            minor_reason_instance = None
                            if minor_reason['id'] or minor_reason['iu']:
                                minor_reason_instance = POOGIMinorReason.objects.filter(is_valid = True, minor_reason_id = minor_reason['minid']).first()
                            poogi_minor_reason_task_instance = TaskPoogiMinorReason(
                                                        task_major_reason = new_major_reason_task_instance,
                                                        minor_reason_code = minor_reason['mincd'],
                                                        minor_reason_desc = minor_reason['mindsc'],
                                                        is_deleted = minor_reason['id'],
                                                        is_updated = minor_reason['iu'],
                                                        minor = minor_reason_instance,
                                                        status = task_status_instance,
                                                        comments = None,
                                                        approver_id = None,
                                                        approver_name = None,
                                                        is_approved = False,
                                                        approved_on = None
                                                    )
                            poogi_minor_reason_task_instances.append(poogi_minor_reason_task_instance)
                        TaskPoogiMinorReason.objects.bulk_create(poogi_minor_reason_task_instances)

                    logger.info('Poogi Reason master tasks created')
            logger.info('Poogi Reason master task Instance and Tasks saved')

            return api_response(msg='Poogi Reason master tasks saved successfully', status_code=status.HTTP_200_OK)
        except Exception as ex:
            logger.error(f"Exception occurred in SavePoogiReasonMasterTaskView: {str(ex)}")
            return api_response(error=f"Object does not exist: {str(ex)}", status_code=status.HTTP_400_BAD_REQUEST)

class GetPoogiReasonMasterTaskByIdView(APIView):    
    @swagger_auto_schema(
        operation_description='Get Poogi Reason Task by Id for Master Management UI',
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )
    def get(self, request):
        try:
            logger.info("Get Poogi Reason Task by id for Master Management UI started")    

            # read data sent in parameters
            task_id = request.GET.get('taskId') # requesterId_datetime
            logger.info('Read parameters for API')

            filter_condition = {}
            if task_id is not None:
                filter_condition = {'task_instance__task_id' : task_id}

            response_data = []
            #create response data            
            tasks = TaskPoogiMajorReason.objects.prefetch_related('plant').prefetch_related('task_instance').filter(**filter_condition).prefetch_related('status').values('id', 'task_instance__id', 'task_instance__task_id', 'task_instance__master_mapper_id',
                                                                                                                                                                               'major_reason_code', 'major_reason_desc', 'plant_id', 'plant__plant_code', 'plant__plant_name', 'status__task_status_id', 'status__task_status_desc', 'comments', 'is_approved', 'approver_id', 'approver_name', 'approved_on','is_updated','is_deleted','major_id')
            
            logger.info('Fetched tasks from TaskPoogiMajorReason')

            #create mijot reason task id list
            major_reason_task_id_list = []
            for major_task in tasks:
                major_reason_task_id_list.append(major_task['id'])

            all_minor_reason_tasks = TaskPoogiMinorReason.objects.filter(task_major_reason_id__in=major_reason_task_id_list).prefetch_related('status').values(
                    'id','minor_reason_code', 'minor_reason_desc', 'status__task_status_id', 'status__task_status_desc', 'comments', 'is_approved', 'approver_id','approver_name', 'approved_on','is_updated','is_deleted','minor_id')
            logger.info('Fetched minor reasons for all major resons in list')

            for task in tasks:
                row =   {
                            'trmId': task['id'],  
                            'majcd': task['major_reason_code'],
                            'majdsc': task['major_reason_desc'],
                            'pl': task['plant_id'],
                            'plcd': task['plant__plant_code'],
                            'plnm': task['plant__plant_name'],
                            'st': task['status__task_status_id'],
                            'stnm': task['status__task_status_desc'],
                            'cm': task['comments'],
                            'ia': task['is_approved'],
                            'aid': task['approver_id'],
                            'anm': task['approver_name'],
                            'aon': task['approved_on'],
                            'tid': task['task_instance__task_id'],
                            'ti_id': task['task_instance__id'],
                            'mmid': task['task_instance__master_mapper_id'],
                            'iu': task['is_updated'],
                            'id': task['is_deleted'],
                            'majId': task['major_id'],
                            'minData':[]
                        }
               
                minor_reason_tasks = all_minor_reason_tasks.filter(task_major_reason_id=task['id'])
                minData = []
                for min_task in minor_reason_tasks:
                    minor_reason = {
                                        'mintid': min_task['id'],
                                        'mincd': min_task['minor_reason_code'],
                                        'mindsc': min_task['minor_reason_desc'],
                                        'st': min_task['status__task_status_id'],
                                        'stnm': min_task['status__task_status_desc'],
                                        'cm': min_task['comments'],
                                        'ia': min_task['is_approved'],
                                        'aid': min_task['approver_id'],
                                        'anm': min_task['approver_name'],
                                        'aon': min_task['approved_on'],
                                        'iu': min_task['is_updated'],
                                        'id': min_task['is_deleted'],
                                        'minid': min_task['minor_id'],

                                    }
                    minData.append(minor_reason)
                row['minData'] = minData
                
                response_data.append(row)
            logger.info("Response data created")

            return api_response(data = response_data, msg="Poogi reason task data fetched successfully", status_code=status.HTTP_200_OK)

        except Exception as ex:
            logger.error(f"Exception occurred in GetTaskByIdView: {str(ex)}")
            return api_response(error=f"Object does not exist: {str(ex)}", status_code=status.HTTP_400_BAD_REQUEST)

class AddPOOGIReasonMasterView(APIView):
    @swagger_auto_schema(
        operation_description="Add POOGI Reason",
        request_body=openapi.Schema(
            type=openapi.TYPE_ARRAY,
            items=openapi.Schema(
                type=openapi.TYPE_OBJECT,
                properties={
                    'tid': openapi.Schema(type=openapi.TYPE_STRING, description='Task Id'),# requesterId_datetime                    
                    'ti_id': openapi.Schema(type=openapi.TYPE_INTEGER, description='Task Instance Id'),# 1 , 2...
                    'uid': openapi.Schema(type=openapi.TYPE_STRING, description='User Id'),
                    'unm': openapi.Schema(type=openapi.TYPE_STRING, description='User name'),                  
                    'mmid': openapi.Schema(type=openapi.TYPE_INTEGER, description='Master mapper Id'),# 3 for Poogi Reason Master  
                    'reasonData':  openapi.Schema(
                        type=openapi.TYPE_ARRAY,
                        items=openapi.Schema(
                            type=openapi.TYPE_OBJECT,
                            properties={
                                'trmId': openapi.Schema(type=openapi.TYPE_STRING, description='Poogi major reason Master Task Id'),
                                'majcd': openapi.Schema(type=openapi.TYPE_STRING, description='Major Reason Code'),
                                'majdsc': openapi.Schema(type=openapi.TYPE_STRING, description='Major Reason Description'),
                                'pl': openapi.Schema(type=openapi.TYPE_INTEGER, description='Plant Id'),
                                'ia': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is Approved'),
                                'ie': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is Existing major Reason'),
                                'id': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is Deleted'),
                                'iu': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is Updated'),
                                'majid': openapi.Schema(type=openapi.TYPE_INTEGER, description='Major Reason Id'), 
                                'cm': openapi.Schema(type=openapi.TYPE_STRING, description='Comment if reason is rejected'),                          
                                'minData':  openapi.Schema(
                                    type=openapi.TYPE_ARRAY,
                                    items=openapi.Schema(
                                        type=openapi.TYPE_OBJECT,
                                        properties={
                                            'mintid': openapi.Schema(type=openapi.TYPE_INTEGER, description='Min reason task id'),
                                            'mincd': openapi.Schema(type=openapi.TYPE_STRING, description='Minor Reason Code'),
                                            'mindsc': openapi.Schema(type=openapi.TYPE_STRING, description='Minor Reason Description'),
                                            'ia': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is Approved'),
                                            'id': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is Deleted'),
                                            'iu': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is Updated'),
                                            'minid': openapi.Schema(type=openapi.TYPE_INTEGER, description='Minor Reason Id'),
                                            'cm': openapi.Schema(type=openapi.TYPE_STRING, description='Comment if reason is rejected'),
                                        },
                                        required=['mintid','mincd','mindsc','ia','ie','id','iu','minid']
                                    )
                                )
                            },
                            required=['trmId','majcd','majdsc','pl','ia','id','iu','minid']
                        )
                    )
                },
                required=['maj_cd', 'maj_desc', 'pl','ia','minData']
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
            logger.info("Add POOGI Reason Processing started")
            # update task intance   /  task POOGI master /  Major MInor reason Master tables

            #get current datetime
            date_time = datetime.now()

            # read data sent in parameters
            for data in request.data:
                task_id = data.get('tid')
                task_instance_id = data.get('ti_id')
                user_id = data.get('uid')   
                user_name = data.get('unm')
                master_mapper_id = data.get('mmid')
                reasons_to_be_added = data.get('reasonData', [])
            logger.info('Read parameters for API')

            task_action_status_instances = TaskActionStatusMaster.objects.all()
            logger.info('Fetched task_action_status_instances from TaskActionStatusMaster')

            task_action_status_dict = {instance.task_status_desc: instance for instance in task_action_status_instances}

            task_action_status_instance_Approved = task_action_status_dict['Approved'] #3
            task_action_status_instance_Rejected = task_action_status_dict['Rejected']#4
            task_action_status_instance_Partially_Approved = task_action_status_dict['Partially Approved']#2
            logger.info('fetched action status instance for action Approved, Rejected and Partially Approved')

            poogi_major_reason_master_tasks = TaskPoogiMajorReason.objects.filter(task_instance_id = task_instance_id) #all major reasons against this tasks
            logger.info('Fetched all major reasons against this task instance')
           
            #update POOGIMajorReason # no need to send poogi reason data # get poogi reason data from poogi major reason task table and insert into Poogi major Reason
            max_maj_r_id =  POOGIMajorReason.objects.order_by('major_reason_id').last().major_reason_id
            logger.info('Fetched max major reason id from POOGIMajorReason Master')

            # set new buffer id
            if max_maj_r_id:
                new_maj_r_id = max_maj_r_id + 1
            else:
                new_maj_r_id = 1

            fields_to_update_poogi_reason_tasks = {'is_approved',
                                                   'approver_id',
                                                   'approver_name',
                                                   'status',
                                                   'approved_on',
                                                   'comments'
                                                   }

            fields_to_update_poogi_minor_reason = {'minor_reason_code',
                                                   'minor_reason_desc'
                                                   }
            fields_to_update_poogi_major_reason = {'major_reason_code',
                                                   'major_reason_desc'
                                                   }

            plant_instances = PlantMaster.objects.filter(is_valid = True)
            min_reason_id_list = []
            for reason in reasons_to_be_added:
                for minR in reason['minData']:
                    min_reason_id_list.append(minR['mintid'])

            minor_reason_tasks = TaskPoogiMinorReason.objects.filter(id__in = min_reason_id_list)

            #start creating major minor reasons and update their statuses in respective table
            approved_major_reason_count = 0
            with transaction.atomic():
                major_reasons_to_be_deleted = []
                major_reasons_to_be_updated = []
                major_reason_tasks_to_update = []

                minor_reasons_to_be_deleted = []
                minor_reasons_to_be_updated = []
                minor_reason_tasks_to_update = []                
                min_reasons_to_create = []
                for reason in reasons_to_be_added:
                    approved_min_r_cnt = 0

                    major_reason_task = poogi_major_reason_master_tasks.filter(id = reason['trmId']).first() # reason['trmId'] is task poogi major reason master id
                    major_reason_task.approver_id = user_id
                    major_reason_task.approver_name =  user_name
                    major_reason_task.approved_on = date_time
                    major_reason_task.comments = reason['cm']
                    
                    if reason['ia'] is True:
                        approved_major_reason_count +=1
                        if reason['ie'] or reason['id'] or reason['iu'] is True:
                            major_reason_instance = POOGIMajorReason.objects.filter(major_reason_id = reason['majid']).first()
                            if reason['id'] is True:
                                major_reason_instance.is_valid = False
                                major_reasons_to_be_deleted.append(major_reason_instance) #if major reason is deleted . delete its corresponding minor reasons
                                minor_reason_instances = POOGIMinorReason.objects.filter(is_valid= True, major_reason_id = major_reason_instance.major_reason_id)
                                for min_r in minor_reason_instances:
                                    min_r.is_valid =False
                                    minor_reasons_to_be_deleted.append(min_r)
                            if reason['iu'] is True:
                                major_reason_instance.major_reason_code = reason['majcd']
                                major_reason_instance.major_reason_desc = reason['majdsc']
                                major_reasons_to_be_updated.append(major_reason_instance)
                        else:
                            plant_instance = plant_instances.filter(plant_id = reason['pl']).first()
                            POOGIMajorReason.objects.create(
                                                major_reason_id = new_maj_r_id, 
                                                major_reason_code = reason['majcd'],
                                                major_reason_desc = reason['majdsc'],
                                                is_valid = True,
                                                plant = plant_instance
                            )                            
                            logger.info('major reason created')
                            major_reason_instance = POOGIMajorReason.objects.filter(major_reason_id = new_maj_r_id).first()                            
                        major_reason_task.is_approved = True
                        major_reason_task.status = task_action_status_instance_Approved 
                                               
                    else:
                        major_reason_task.is_approved = False
                        major_reason_task.status = task_action_status_instance_Rejected

                    for minR in reason['minData']: # add minor reasons
                        minor_reason_task = minor_reason_tasks.filter(id = minR['mintid']).first()
                        
                        minor_reason_task.approver_id = user_id
                        minor_reason_task.approver_name =  user_name                            
                        minor_reason_task.approved_on = date_time
                        minor_reason_task.comments = minR['cm']
                        
                        if minR['ia'] is True:
                            if minR['id'] or minR['iu'] is True:
                                minor_reason_instance = POOGIMinorReason.objects.filter(minor_reason_id = minR['minid']).first()
                                if minR['id'] is True:
                                    minor_reason_instance.is_valid  = False
                                    minor_reasons_to_be_deleted.append(minor_reason_instance)
                                if minR['iu'] is True:
                                    minor_reason_instance.minor_reason_code = minR['mincd']
                                    minor_reason_instance.minor_reason_desc = minR['mindsc']
                                    minor_reasons_to_be_updated.append(minor_reason_instance)
                            else:                              
                                min_reason_to_create = POOGIMinorReason(
                                            minor_reason_code = minR['mincd'],
                                            minor_reason_desc = minR['mindsc'],
                                            is_valid = True,
                                            major_reason = major_reason_instance
                                )
                                min_reasons_to_create.append(min_reason_to_create)

                            approved_min_r_cnt +=1                            
                            minor_reason_task.is_approved = True
                            minor_reason_task.status = task_action_status_instance_Approved                            
                        else: 
                            minor_reason_task.is_approved = False
                            minor_reason_task.status = task_action_status_instance_Rejected
                        minor_reason_tasks_to_update.append(minor_reason_task)                    

                    if (reason['ie'] is True) and (reason['id'] or reason['iu'] is False) and (reason['ia'] is False):
                        if approved_min_r_cnt < len(reason['minData']):
                            major_reason_task.is_approved = False
                            major_reason_task.status = task_action_status_instance_Rejected
                        if approved_min_r_cnt == len(reason['minData']):
                            approved_major_reason_count +=1
                            major_reason_task.is_approved = True
                            major_reason_task.status = task_action_status_instance_Approved
                        else:
                            major_reason_task.is_approved = False
                            major_reason_task.status = task_action_status_instance_Partially_Approved
                    major_reason_tasks_to_update.append(major_reason_task)

                    new_maj_r_id += 1

                if 0 < len(major_reasons_to_be_updated):
                    POOGIMajorReason.objects.bulk_update(major_reasons_to_be_updated, fields_to_update_poogi_major_reason)
                if 0 < len(major_reasons_to_be_deleted):
                    POOGIMajorReason.objects.bulk_update(major_reasons_to_be_deleted, ['is_valid'])
                if 0 < len(major_reason_tasks_to_update):
                    TaskPoogiMajorReason.objects.bulk_update(major_reason_tasks_to_update, fields_to_update_poogi_reason_tasks)
                if 0 < len(min_reasons_to_create):
                    POOGIMinorReason.objects.bulk_create(min_reasons_to_create)        
                if 0 < len(minor_reasons_to_be_updated):
                    POOGIMinorReason.objects.bulk_update(minor_reasons_to_be_updated, fields_to_update_poogi_minor_reason)
                if 0 < len(minor_reasons_to_be_deleted):
                    POOGIMinorReason.objects.bulk_update(minor_reasons_to_be_deleted, ['is_valid'])
                if 0 < len(minor_reason_tasks_to_update):
                    TaskPoogiMinorReason.objects.bulk_update(minor_reason_tasks_to_update, fields_to_update_poogi_reason_tasks)
                logger.info('Major Minor reasons task created/updated/deleted')

                    

                #update task Instance
                task_instances = []
                task_instance = TaskInstances.objects.filter(task_id = task_id, id = task_instance_id, master_mapper_id = master_mapper_id).first()
                task_instances.append(task_instance)
                logger.info('Fetched task instance to be updated and assigned task status')
                for task_instance in task_instances:
                    if approved_major_reason_count == len(reasons_to_be_added):
                        task_instance.task_status = task_action_status_instance_Approved
                    elif approved_major_reason_count == 0:
                        task_instance.task_status = task_action_status_instance_Rejected
                    else:
                        task_instance.task_status = task_action_status_instance_Partially_Approved  
                TaskInstances.objects.bulk_update(task_instances, ['task_status'])
                logger.info('Task Instance updated')

            logger.info('Added poogi reasons to major reason master and minor reason master')

            return api_response(msg='Reasons(s) added successfully', status_code=status.HTTP_200_OK)
           
        except Exception as ex:
            logger.error(f"Exception occurred in AddPOOGIReasonMasterView: {str(ex)}")
            return api_response(error=f"Exception occurred in AddPOOGIReasonMasterView : {str(ex)}", status_code=status.HTTP_400_BAD_REQUEST)

class SavePoogiReasonDraftView(APIView):
    @swagger_auto_schema(
        operation_description="Save Poogi Reason draft for Master Mgmt UI",
        request_body=openapi.Schema(
            type=openapi.TYPE_ARRAY,
            items=openapi.Schema(
                type=openapi.TYPE_OBJECT,
                properties={
                    'mid': openapi.Schema(type=openapi.TYPE_INTEGER, description='Master Id'),# 503
                    'unm': openapi.Schema(type=openapi.TYPE_STRING, description='User name'),
                    'uid': openapi.Schema(type=openapi.TYPE_STRING, description='User Id'),
                    'at': openapi.Schema(type=openapi.TYPE_STRING, description='Action Type'),
                    'reasonData':  openapi.Schema(
                        type=openapi.TYPE_ARRAY,
                        items=openapi.Schema(
                            type=openapi.TYPE_OBJECT,
                            properties={
                                'majcd': openapi.Schema(type=openapi.TYPE_STRING, description='Major Reason Code'),
                                'majdsc': openapi.Schema(type=openapi.TYPE_STRING, description='Major Reason Description'),
                                'pl': openapi.Schema(type=openapi.TYPE_INTEGER, description='Plant Id'),
                                'err': openapi.Schema(type=openapi.TYPE_STRING, description='Major Reason Error'),
                                'ie': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is Existing Major Reason'),
                                'id': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is Deleted'),
                                'iu': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is Updated'),
                                'majid': openapi.Schema(type=openapi.TYPE_INTEGER, description='Major Reason Id'),
                                'minData':  openapi.Schema(
                                    type=openapi.TYPE_ARRAY,
                                    items=openapi.Schema(type=openapi.TYPE_OBJECT,
                                                         properties={
                                                             'mincd': openapi.Schema(type=openapi.TYPE_STRING, description='Minor Reason Code'),
                                                             'mindsc': openapi.Schema(type=openapi.TYPE_STRING, description='Minor Reason Description'),
                                                             'err': openapi.Schema(type=openapi.TYPE_STRING, description='Minor Reason Error'),
                                                             'id': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is Deleted'),
                                                             'iu': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is Updated'),
                                                             'minid': openapi.Schema(type=openapi.TYPE_INTEGER, description='Minor Reason Id'),
                                                         },
                                                         required=['mincd','mindsc','err','id','iu','minid']
                                                         )
                                )
                            },
                            required=['majcd','majdsc','pl','err','ie','id','iu','minData','majid']
                        )
                    )
                },
                required=['mid', 'unm', 'uid', 'reasonData']
            )
        ),
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )

    def put(self, request):
        try:
            # read data sent in parameters
            for data in request.data:
                user_name = data.get('unm')
                user_id = data.get('uid')
                param_master_id = data.get('mid')
                action_type = data.get('at')
                reasons_to_be_added = data.get('reasonData', [])
            logger.info('Read parameters for API')

             # get master mapper instance
            master_mapper_instance = MasterMapper.objects.filter(is_valid = True, master_id = param_master_id).first()
            logger.info('Fetched Master Mapper instance')

            #get current date time
            date_time = datetime.now().strftime("%Y%m%d%H%M%S")
            new_draft_id = user_id +'_'+ date_time
            logger.info('current date time is assigned to a variable')

            #get action type instance
            action_type_instance = TaskActionTypeMaster.objects.filter(action_type_desc=action_type).first()
            logger.info('Fetched action type instance')

            plant_instances = PlantMaster.objects.filter(is_valid = True)
            logger.info('Fetched all valid plant instances')
            with transaction.atomic():
                    DraftInstances.objects.create(
                                                    draft_id= new_draft_id,
                                                    action_type=action_type_instance,
                                                    user_name= user_name,
                                                    user_id= user_id,
                                                    created_on = datetime.now(),
                                                    last_modified_on=datetime.now(),
                                                    search_keys = master_mapper_instance.display_name,
                                                    master_mapper = master_mapper_instance
                                                    )
                    #create draft reason data instances
                    new_row_id = 1
                    minor_reason_draft_data_instances = []
                    for major_reason in reasons_to_be_added:
                        plant_instance = plant_instances.filter(plant_id = major_reason['pl']).first()
                        major_instance = None
                        if major_reason['ie'] or major_reason['id'] or major_reason['iu']:
                            major_instance = POOGIMajorReason.objects.filter(is_valid = True, major_reason_id = major_reason['majid']).first()
                        PoogiMajorReasonDraft.objects.create(
                                                    row_id=new_row_id,
                                                    major_reason_code = major_reason['majcd'],
                                                    major_reason_desc = major_reason['majdsc'],
                                                    plant = plant_instance,
                                                    draft_instance_id = new_draft_id,
                                                    error = major_reason['err'],
                                                    is_existing = major_reason['ie'],
                                                    is_deleted = major_reason['id'],
                                                    is_updated = major_reason['iu'],
                                                    major = major_instance
                                                )                        

                        major_reason_draft_instance = PoogiMajorReasonDraft.objects.filter(draft_instance_id = new_draft_id, row_id = new_row_id).first()
                        new_row_id +=1
                        min_res_row_id = 1
                        for min_res in major_reason['minData']:
                            minor_reason_instance = None
                            if min_res['id'] or min_res['iu']:
                                minor_reason_instance = POOGIMinorReason.objects.filter(is_valid = True, minor_reason_id = min_res['minid']).first()
                            minor_reason_draft_data_instance = PoogiMinorReasonDraft(
                                row_id = min_res_row_id,
                                minor_reason_code = min_res['mincd'],
                                minor_reason_desc = min_res['mindsc'],
                                major_reason_draft = major_reason_draft_instance,
                                error = min_res['err'],
                                is_deleted = min_res['id'],
                                is_updated = min_res['iu'],
                                minor = minor_reason_instance
                            )
                            min_res_row_id +=1
                            minor_reason_draft_data_instances.append(minor_reason_draft_data_instance)
                    PoogiMinorReasonDraft.objects.bulk_create(minor_reason_draft_data_instances)
            logger.info('Draft instance and poogi reason draft created')

            return api_response(msg='Poogi Reason Draft saved successfully', status_code=status.HTTP_200_OK)

        except Exception as e:
            logger.error(f"Exception occurred SavePoogiReasonDraftView: {str(e)}")
            return api_response(error=str(e), status_code=status.HTTP_400_BAD_REQUEST)


class UpdatePoogiReasonDraftView(APIView):
    @swagger_auto_schema(
        operation_description="Update Poogi Reason Draft for Master Mgmt UI",
        request_body=openapi.Schema(
            type=openapi.TYPE_ARRAY,
            items=openapi.Schema(
                type=openapi.TYPE_OBJECT,
                properties={
                    'did': openapi.Schema(type=openapi.TYPE_STRING, description='Draft Instance Id'), #503
                    'reasonData':  openapi.Schema(
                        type=openapi.TYPE_ARRAY,
                        items=openapi.Schema(
                            type=openapi.TYPE_OBJECT,
                            properties={
                                'rid': openapi.Schema(type=openapi.TYPE_STRING, description='row id of particular instance'),
                                'majcd': openapi.Schema(type=openapi.TYPE_STRING, description='Major Reason Code'),
                                'majdsc': openapi.Schema(type=openapi.TYPE_STRING, description='Major Reason Description'),
                                'pl': openapi.Schema(type=openapi.TYPE_INTEGER, description='Plant Id'),
                                'err': openapi.Schema(type=openapi.TYPE_STRING, description='Major Reason Error'),
                                'ie': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is Existing Major Reason'),
                                'minData':  openapi.Schema(
                                    type=openapi.TYPE_ARRAY,
                                    items=openapi.Schema(type=openapi.TYPE_OBJECT,
                                                         properties={
                                                             'rid': openapi.Schema(type=openapi.TYPE_STRING, description='row id of particular instance'),
                                                             'mincd': openapi.Schema(type=openapi.TYPE_STRING, description='Minor Reason Code'),
                                                             'mindsc': openapi.Schema(type=openapi.TYPE_STRING, description='Minor Reason Description'),
                                                             'err': openapi.Schema(type=openapi.TYPE_STRING, description='Minor Reason Error'),
                                                         },
                                                         required=['mincd','mindsc','err']
                                                         )
                                )
                            },
                            required=['majcd','majdsc','pl','err','ie','minData']
                        )
                    )
                },
                required=['did','reasonData']
            )
        ),
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )
    
    def put(self, request):
        try:
            # this api will update buffer draft saved
            # read data sent in parameters
            for data in request.data:
                draft_instance_id = data.get('did')
                reasons_to_be_updated = data.get('reasonData', [])
            logger.info('Read parameters for API')
            
            draft_instance_to_update =[]
            draft_instance = DraftInstances.objects.filter(draft_id=draft_instance_id).first()
            logger.info('Fetched draft instance to be updated')
            draft_instance.last_modified_on = datetime.now()
            draft_instance_to_update.append(draft_instance)

            plant_instances = PlantMaster.objects.filter(is_valid = True)
            logger.info('Fetched all valid Plant instances')
            major_reason_draft_data_instances = PoogiMajorReasonDraft.objects.filter(draft_instance_id=draft_instance_id)
            logger.info('Fetched major reason draft data instances to be updated')

            major_reason_draft_data = PoogiMajorReasonDraft.objects.filter(draft_instance_id=draft_instance_id).values('id')
            logger.info('Fetched major reason draft data for Ids')

            # collect major rrason ids
            major_reason_id_list =[]
            for reason in major_reason_draft_data:
                major_reason_id_list.append(reason['id'])

            all_minor_reason_draft_data_instances = PoogiMinorReasonDraft.objects.filter(major_reason_draft_id__in = major_reason_id_list)
            logger.info('Fetched major reason draft data instances to be updated')

            major_reason_draft_instances_to_update = []
            minor_reason_draft_instances_to_update = []
            for maj_reason in reasons_to_be_updated:
                major_reason_draft_instance = major_reason_draft_data_instances.filter(row_id=maj_reason['rid']).first()
                plant_instance = plant_instances.filter(plant_id=maj_reason['pl']).first()
                major_reason_draft_instance.major_reason_code = maj_reason['majcd']
                major_reason_draft_instance.major_reason_desc = maj_reason['majdsc']
                major_reason_draft_instance.is_existing = maj_reason['ie']
                major_reason_draft_instance.plant = plant_instance
                major_reason_draft_instance.error = maj_reason['err']

                major_reason_draft_instances_to_update.append(major_reason_draft_instance)

                minor_reason_draft_data_instances = all_minor_reason_draft_data_instances.filter(major_reason_draft_id = major_reason_draft_instance.id)
                for min_reason in maj_reason['minData']:
                    minor_reason_draft_instance = minor_reason_draft_data_instances.filter(row_id=min_reason['rid']).first()
                    minor_reason_draft_instance.major_reason_draft = major_reason_draft_instance
                    minor_reason_draft_instance.minor_reason_code = min_reason['mincd']
                    minor_reason_draft_instance.minor_reason_desc = min_reason['mindsc']
                    minor_reason_draft_instance.error = min_reason['err']

                    minor_reason_draft_instances_to_update.append(minor_reason_draft_instance)
               

            fields_to_update_major_reason_draft = {'major_reason_code',
                                          'major_reason_desc',
                                          'is_existing',
                                          'plant',
                                          'error',
                                          }

            fields_to_update_minor_reason_draft = {'minor_reason_code',
                                          'minor_reason_desc',
                                          'major_reason_draft_id',
                                          'error'
                                          }

            with transaction.atomic():
                DraftInstances.objects.bulk_update(draft_instance_to_update, ['last_modified_on'])
                PoogiMajorReasonDraft.objects.bulk_update(major_reason_draft_instances_to_update, fields_to_update_major_reason_draft)
                PoogiMinorReasonDraft.objects.bulk_update(minor_reason_draft_instances_to_update, fields_to_update_minor_reason_draft)
            logger.info('Updated draft instance and major minor reason draft data')

            return api_response(msg='Poogi Reason draft updated successfully', status_code=status.HTTP_200_OK)

        except Exception as ex:
            logger.error(f"Exception occurred UpdatePoogiReasonDraftView: {str(ex)}")
            return api_response(error=str(ex), status_code=status.HTTP_400_BAD_REQUEST)


class GetPoogiReasonDraftDataView(APIView):
    pagination = CustomPagination
    @swagger_auto_schema(
        operation_description="Get Poogi Reason Draft data for Master Management UI",
        manual_parameters=[
            openapi.Parameter('did', openapi.IN_QUERY, description="Draft Id", type=openapi.TYPE_STRING), # Draft Instance Id
            openapi.Parameter('mid', openapi.IN_QUERY, description="Master Id", type=openapi.TYPE_INTEGER) #3
        ],
         responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No data Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )

    def get(self, request):
        try:
            logger.info("Get Poogi Reason draft data for Master Management UI started")    
            poogi_reason_draft_id =  request.GET.get('did')

            #get poogi draft data
            poogi_major_reason_draft_data = PoogiMajorReasonDraft.objects.filter(draft_instance_id=poogi_reason_draft_id).prefetch_related('plant').values(
                'id','row_id', 'major_reason_code', 'major_reason_desc','plant__plant_id','plant__plant_code','plant__plant_name','draft_instance_id', 'error','is_deleted','is_updated','is_existing')
            logger.info('Fetched buffer draft data')

            #create response data
            response_data = []
            for major_reason in poogi_major_reason_draft_data:
                row =   {  
                            'rid': major_reason['row_id'],
                            'majcd': major_reason['major_reason_code'],
                            'majdsc': major_reason['major_reason_desc'],
                            'plid': major_reason['plant__plant_id'],
                            'plcd': major_reason['plant__plant_code'],
                            'plnm': major_reason['plant__plant_name'],
                            'did': major_reason['draft_instance_id'],
                            'err': major_reason['error'],
                            'ie': major_reason['is_existing'],
                            'id': major_reason['is_deleted'],
                            'iu': major_reason['is_updated'],
                            'minData': []
                        }

                minor_reason_tasks = PoogiMinorReasonDraft.objects.filter(major_reason_draft_id=major_reason['id']).values(
                    'id','row_id','minor_reason_code', 'minor_reason_desc', 'error','is_deleted')
                minData = []
                for min_task in minor_reason_tasks:
                    minor_reason = {
                                        'minid': min_task['id'],
                                        'minrid': min_task['row_id'],
                                        'mincd': min_task['minor_reason_code'],
                                        'mindsc': min_task['minor_reason_desc'],
                                        'err': min_task['error'],
                                        'id': min_task['is_deleted'],
                                        'iu': major_reason['is_updated'],
                                    }
                    minData.append(minor_reason)
                row['minData'] = minData
                response_data.append(row)
            logger.info("Response data created")

            paginator = CustomPagination()
            paginated_response_data = paginator.paginate_queryset(response_data, request)

            return paginator.get_paginated_response(paginated_response_data, msg="Poogi Reason draft data fetched successfully", status_code=status.HTTP_200_OK)

        except Exception as ex:
            logger.error(f"Exception occurred in GetPoogiReasonDraftDataView: {str(ex)}")
            return api_response(error=f"Object does not exist: {str(ex)}", status_code=status.HTTP_400_BAD_REQUEST)

class GetCalendarDataForMasterMgmtView(APIView):
    @swagger_auto_schema(
        operation_description="Get Calendar data for Master Mgmt UI",
         manual_parameters=[
            openapi.Parameter('masterId', openapi.IN_QUERY, description="Master Id", type=openapi.TYPE_INTEGER), #504
        ],
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )

    def put(self, request):
        try:
            param_master_id = request.GET.get('masterId')
            logger.info('Read master id sent in parameter')
        
            filter_data = request.data
            logger.info('Fetched Filter data')
             #read MDM confog data
            master_mapper_data = MasterMapper.objects.filter(is_valid = True, master_id = param_master_id).values('id')
            master_mapper_id = master_mapper_data[0]['id']
            logger.info('Fetched Master Mapper Id')

            #read MDM confog data
            mdm_config_data = MDMConfiguration.objects.filter(is_valid = True, master_mapper_id = master_mapper_id).values('col_code','table_field')
            logger.info('Fetched MDM Config data')
            holiday_data = PlantHolidayList.objects.filter(is_valid = True).prefetch_related('ccr_group').prefetch_related('plant').values('id', 'is_week_day', 'day_of_week', 'holiday_start_date', 'holiday_end_date', 'is_working_day', 'description',
                                                                                                                    'ccr', 'ccr__ccr_name', 'plant', 'plant__plant_name', 'repeatation_bucket', 'repeat_duration_in_weeks')
            logger.info('Fetched holiday list data')

    
           #get filtered buffer data
            filtered_calendar_data = filter_calendar_data_by_params_master_mgmt(holiday_data, filter_data)
            logger.info('Fetched filtered buffer data')

            # map table fields and get data according to col_code for each field 
            field_to_code_mapping = {entry['table_field']: entry['col_code'] for entry in mdm_config_data}
            col_code_wise_calendar_data = []
            for holiday_entry in filtered_calendar_data:
                new_entry = {}
                for key, value in holiday_entry.items():
                    # If the key matches a table_field, replace it with col_code
                    new_key = field_to_code_mapping.get(key, key)
                    new_entry[new_key] = value
                col_code_wise_calendar_data.append(new_entry)
            logger.info("created a calendar data collection based on column code")

            return api_response(col_code_wise_calendar_data, msg="Calendar data fetched successfully", status_code=status.HTTP_200_OK)         

        except Exception as e:
            logger.error(f"Exception occurred GetCalendarDataForMasterMgmtView: {str(e)}")
            return api_response(error=str(e), status_code=status.HTTP_400_BAD_REQUEST)

def filter_calendar_data_by_params_master_mgmt(queryset, filters):
          
    calendar_filters = {
        'is_week_day': filters.get('iwd', {}),
        'day_of_week': filters.get('dow', {}),
        'holiday_start_date': filters.get('sd', {}),
        'holiday_end_date': filters.get('ed', {}),
        'is_working_day': filters.get('iwd', {}),
        'description': filters.get('dsc', {}),
        'ccr' : filters.get('cid', {}),
        'ccr__ccr_name': filters.get('cnm', {}),
        'plant' : filters.get('pl', {}),
        'plant__plant_name' : filters.get('plnm', {}),
        'repeatation_bucket' : filters.get('rb', {}),
        'repeat_duration_in_weeks' : filters.get('rw', {}),

    }
    if calendar_filters:
        return filter_data_by_params(queryset, calendar_filters)
    else:
        return queryset

class SaveCalendarTaskView(APIView):
    @swagger_auto_schema(
        operation_description="Save Calendar task for Master Mgmt UI",
        request_body=openapi.Schema(
            type=openapi.TYPE_OBJECT,
            properties={
                'mid': openapi.Schema(type=openapi.TYPE_INTEGER, description='Master Id'), # 502
                'unm': openapi.Schema(type=openapi.TYPE_STRING, description='User name'),
                'uid': openapi.Schema(type=openapi.TYPE_STRING, description='User id'),
                'cData':  openapi.Schema(
                    type=openapi.TYPE_ARRAY,
                    items=openapi.Schema(
                        type=openapi.TYPE_OBJECT,
                        properties={
                            'iwkd': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is Week Day'),
                            'dow': openapi.Schema(type=openapi.TYPE_STRING, description='Day of week'),
                            'sd': openapi.Schema(type=openapi.TYPE_STRING, description='Holiday Start date'),
                            'ed': openapi.Schema(type=openapi.TYPE_STRING, description='Holiday end date'),
                            'iwd': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is Working Day'),
                            'dsc': openapi.Schema(type=openapi.TYPE_STRING, description='Holiday Description'),
                            'ccr': openapi.Schema(type=openapi.TYPE_INTEGER, description='CCR Id'),
                            'pl': openapi.Schema(type=openapi.TYPE_INTEGER, description='Plant Id'),
                            'rb': openapi.Schema(type=openapi.TYPE_STRING, description='Repeatation Buckect Weekly/Monthly'),
                            'rd': openapi.Schema(type=openapi.TYPE_INTEGER, description='Repeatation Duration in Weeks'),
                            'iu': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is existing data updated'),
                            'id': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is existing data deleted'),
                            'hlid': openapi.Schema(type=openapi.TYPE_INTEGER, description='Holiday List table Id'),
                        },
                        required=['iwkd', 'dow', 'sd', 'ed', 'iwd', 'dsc', 'ccr', 'pl', 'rb', 'rd','iu', 'id', 'hlid']
                    )
                )
            },
            required=['mid', 'unm', 'uid', 'cData']

        ),
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )   

    def put(self, request):
        try:
            # this api will save data in TaskInstances and TaskCCRMaster model
            # read data sent in parameters
            user_id = request.data.get('uid')
            user_name = request.data.get('unm')
            param_master_id = request.data.get('mid')  # 502
            calendar_data_to_be_added = request.data.get('cData', [])
            approvers = request.data.get('all_users')
            logger.info('Read parameters for API')

            
            #get comma separated approver id list from approvers
            approver_id_list = ','.join(str(approver['id']) for approver in approvers)

            # get master mapper instance
            master_mapper_instance = MasterMapper.objects.filter(is_valid=True, master_id=param_master_id).first()
            logger.info('Fetched Master Mapper instance')

            # get task status instance
            task_status_instance = TaskActionStatusMaster.objects.filter(task_status_desc='Pending').first()
            logger.info('Fetched Task Status instance')

            # get current date time
            date_time = datetime.now().strftime("%Y%m%d%H%M%S")
            new_task_id = user_id + '_' + date_time
            logger.info('current date time is assigned to a variable')

            # get action type instance
            action_type_instance = TaskActionTypeMaster.objects.filter(action_type_desc='Add').first()
            logger.info('Fetched action type instance')
            
            # create draft ccr data instances

            ccr_instances = CCRMaster.objects.filter(is_valid = True)
            logger.info('Fetched all valid  CCR instances')
            plant_instances = PlantMaster.objects.filter(is_valid = True)
            logger.info('Fetched all valid  Plant instances')

            calendar_task_instances = []
            with transaction.atomic():
                    TaskInstances.objects.create(
                        task_id=new_task_id,
                        created_on=datetime.now(),
                        task_name='Add - Calendar Holiday',
                        approver_ids= approver_id_list,
                        requester_id=user_id,
                        requester_name=user_name,
                        task_status=task_status_instance,
                        master_mapper=master_mapper_instance,
                        action_type=action_type_instance
                    )
                    logger.info('Task Instance created')
                    new_task_instance = TaskInstances.objects.filter(task_id = new_task_id).first()
                    logger.info('Fetched new Task Instance')

                    for calendar_data in calendar_data_to_be_added:
                        ccr_instance = ccr_instances.filter(ccr_id = calendar_data['ccr']).first()
                        logger.info('Fetched CCR instance')
                        plant_instance = plant_instances.filter(plant_id = calendar_data['pl']).first()
                        logger.info('Fetched plant instance')
                        plant_holiday_day_instance = None
                        if calendar_data['hlid'] is not None:
                            plant_holiday_day_instance = PlantHolidayList.objects.filter(id = calendar_data['hlid']).first()
                        calendar_task_instance =  TaskCalendarMaster(
                                                    task_instance = new_task_instance,
                                                    is_week_day = calendar_data['iwkd'],
                                                    day_of_week = calendar_data['dow'],
                                                    holiday_start_date = calendar_data['sd'],
                                                    holiday_end_date = calendar_data['ed'],
                                                    is_working_day = calendar_data['iwd'],
                                                    description = calendar_data['dsc'],                                                    
                                                    repeatation_bucket = calendar_data['rb'],
                                                    repeat_duration_in_weeks = calendar_data['rd'],
                                                    ccr = ccr_instance,
                                                    plant = plant_instance,
                                                    status = task_status_instance,
                                                    comments = None,
                                                    approver_id = None,
                                                    approver_name = None,
                                                    is_approved = False,
                                                    approved_on = None,
                                                    is_updated = calendar_data['iu'],
                                                    is_deleted = calendar_data['id'],
                                                    plant_holiday = plant_holiday_day_instance
                                                )
                        calendar_task_instances.append(calendar_task_instance)
                    
                    TaskCalendarMaster.objects.bulk_create(calendar_task_instances)
                    logger.info('Calendar Holiday tasks created')
            logger.info('Calendar Holiday tasks saved')

            return api_response(msg='Calendar Holiday tasks saved successfully', status_code=status.HTTP_200_OK)
        except Exception as ex:
            logger.error(f"Exception occurred in SaveCalendarTaskView: {str(ex)}")
            return api_response(error=f"Object does not exist: {str(ex)}", status_code=status.HTTP_400_BAD_REQUEST)

class GetCalendarTaskByIdView(APIView):
    @swagger_auto_schema(
        operation_description='Get Calendar Task by Id for Master Management UI',
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )
    def get(self, request):
        try:
            logger.info('Get Calendar Task by id for Master Management UI started')    

            # read data sent in parameters
            task_id = request.GET.get('taskId') # requesterId_datetime            
            logger.info('Read parameters for API')

            filter_condition = {}
            if task_id is not None:
                filter_condition = {'task_instance__task_id' : task_id}

            response_data = []
            #create response data            
            tasks = TaskCalendarMaster.objects.prefetch_related('plant').prefetch_related('ccr').prefetch_related('task_instance').filter(**filter_condition).values('id', 'task_instance__id', 'task_instance__task_id',
                                                                                                                                                                      'task_instance__master_mapper_id', 'is_week_day', 'day_of_week', 'holiday_start_date', 'holiday_end_date', 'is_working_day', 'description', 'repeatation_bucket', 'repeat_duration_in_weeks', 'ccr_id', 'ccr__ccr_name', 'plant_id', 'plant__plant_name'
                                                                                                                                                                      , 'is_approved','approver_id','approver_name','approved_on', 'is_deleted','is_updated','plant_holiday_id','comments')
            for task in tasks:
                row =   {
                            'tcmId': task['id'], 
                            'iwkd': task['is_week_day'],
                            'dow': task['day_of_week'],
                            'sd': task['holiday_start_date'],
                            'ed': task['holiday_end_date'],
                            'iwd': task['is_working_day'],
                            'dsc': task['description'],
                            'rb': task['repeatation_bucket'],
                            'rd': task['repeat_duration_in_weeks'],
                            'ccr': task['ccr_id'],
                            'cnm': task['ccr__ccr_name'],
                            'pl': task['plant_id'],
                            'pnm': task['plant__plant_name'],
                            'cm': task['comments'],
                            'ia': task['is_approved'],
                            'aid': task['approver_id'],
                            'anm': task['approver_name'],
                            'aon': task['approved_on'],
                            'tid': task['task_instance__task_id'],
                            'ti_id': task['task_instance__id'],
                            'mmid': task['task_instance__master_mapper_id'],
                            'iu': task['is_updated'],
                            'id': task['is_deleted'],
                            'hlid': task['plant_holiday_id'],
                        }
                response_data.append(row)
            logger.info("Response data created")

            return api_response(data = response_data, msg="Calendar task data fetched successfully", status_code=status.HTTP_200_OK)

        except Exception as ex:
            logger.error(f"Exception occurred in GetCalendarTaskByIdView: {str(ex)}")
            return api_response(error=f"Object does not exist: {str(ex)}", status_code=status.HTTP_400_BAD_REQUEST)

class AddCalendarMasterView(APIView):
    @swagger_auto_schema(
        operation_description="Add Calendar Holidays to Holiday List Table",
        request_body=openapi.Schema(
            type=openapi.TYPE_ARRAY,
            items=openapi.Schema(
                type=openapi.TYPE_OBJECT,
                properties={
                    'tid': openapi.Schema(type=openapi.TYPE_STRING, description='Task Id'),#requesterId_datetime
                    'ti_id': openapi.Schema(type=openapi.TYPE_INTEGER, description='Task Instance Id'), # 1 , 2...
                    'uid': openapi.Schema(type=openapi.TYPE_STRING, description='User Id'),
                    'unm': openapi.Schema(type=openapi.TYPE_STRING, description='User name'),
                    'mmid': openapi.Schema(type=openapi.TYPE_INTEGER, description='Master mapper Id'), # 4 for Calendar Master
                    'cData':  openapi.Schema(
                        type=openapi.TYPE_ARRAY,
                        items=openapi.Schema(
                            type=openapi.TYPE_OBJECT,
                            properties={
                                'tcmId': openapi.Schema(type=openapi.TYPE_STRING, description='Calendar Master Task Id'),
                                'iwkd': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is Week Day'),
                                'dow': openapi.Schema(type=openapi.TYPE_STRING, description='Day of week'),
                                'sd': openapi.Schema(type=openapi.TYPE_STRING, description='Holiday Start date'),
                                'ed': openapi.Schema(type=openapi.TYPE_STRING, description='Holiday end date'),
                                'iwd': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is Working Day'),
                                'dsc': openapi.Schema(type=openapi.TYPE_STRING, description='Holiday Description'),
                                'ccr': openapi.Schema(type=openapi.TYPE_INTEGER, description='CCR Id'),
                                'pl': openapi.Schema(type=openapi.TYPE_INTEGER, description='Plant Id'),
                                'rb': openapi.Schema(type=openapi.TYPE_STRING, description='Repeatation Buckect Weekly/Monthly'),
                                'rd': openapi.Schema(type=openapi.TYPE_INTEGER, description='Repeatation Duration in Weeks'),
                                'ia': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is Approved'),
                                'iu': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is existing data updated'),
                                'id': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is existing data deleted'),
                                'hlid': openapi.Schema(type=openapi.TYPE_INTEGER, description='Holiday List table Id if updated and deleted'),
                                'cm': openapi.Schema(type=openapi.TYPE_STRING, description='Comment if any row is rejected')
                            },
                            required=['tcmId', 'iwkd', 'dow', 'sd', 'ed', 'iwd', 'dsc', 'ccr', 'pl', 'rb', 'rd', 'ia','iu', 'id','hlid', 'cm']
                        )
                    )
                },
                required=['mid','uid', 'unm','mmid','cData']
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
            logger.info("Add to Calendar Master Processing started")
            # update task intance   /  task Calendar master /  Plant Holiday List

            #get current datetime
            date_time = datetime.now()

            # read data sent in parameters
            for data in request.data:
                task_id = data.get('tid')
                task_instance_id = data.get('ti_id')
                user_id = data.get('uid')
                user_name = data.get('unm')
                master_mapper_id = data.get('mmid')
                calendar_data_to_be_added = data.get('cData', [])
            logger.info('Read parameters for API')

            task_action_status_instances = TaskActionStatusMaster.objects.all()
            logger.info('Fetched task_action_status_instances from TaskActionStatusMaster')

            task_action_status_instance_Approved = task_action_status_instances.filter(task_status_desc = 'Approved').first() #3
            task_action_status_instance_Rejected = task_action_status_instances.filter(task_status_desc = 'Rejected').first() #4
            task_action_status_instance_Partially_Approved = task_action_status_instances.filter(task_status_desc = 'Partially Approved').first() #2
            logger.info('Fetched action status instance for action Approved, Rejected and Partially Approved')

            calendar_master_tasks = TaskCalendarMaster.objects.filter(task_instance_id = task_instance_id)
            logger.info('Fetched CCR master task instance')
           
            #update Calendar <aster # no need to send ccr data
            # get ccr data from buffer task table and insert into ccr master
            max_holiday_data_id =  PlantHolidayList.objects.order_by('id').last().id
            logger.info('Fetched max max_holiday_data_id from Plant Holiday List')

            # set new holiday data id
            if max_holiday_data_id:
                new_holiday_data_id = max_holiday_data_id + 1
            else:
                new_holiday_data_id = 1

            ccr_instances = CCRMaster.objects.filter(is_valid = True)
            logger.info('Fetched all valid CCR instances')
            plant_instances = PlantMaster.objects.filter(is_valid = True)
            logger.info('Fetched all valid Plant instances')

            calendar_data_to_create = []
            plant_holiday_records_to_delete = []
            plant_holiday_records_to_update = []
            calendar_master_tasks_to_update = []
            approved_record_count = 0
            for calendar_data in calendar_data_to_be_added:
                tcmId = calendar_data['tcmId'] #task calendar master id                
                task = calendar_master_tasks.filter(id = tcmId).first()
                task.approver_id = user_id
                task.approver_name =  user_name
                task.approved_on = date_time
                task.comments = calendar_data['cm']
                if calendar_data['ia'] is True:
                    approved_record_count +=1
                    if calendar_data['id'] or calendar_data['iu'] is True:
                        plant_holiday_instance = PlantHolidayList.objects.filter(id = calendar_data['hlid']).first()
                        if calendar_data['id'] is True:
                            plant_holiday_instance.is_valid = False
                            plant_holiday_records_to_delete.append(plant_holiday_instance) #if major reason is deleted . delete its corresponding minor reasons                           
                        if calendar_data['iu'] is True:
                            plant_holiday_instance.is_week_day = calendar_data['iwkd']
                            plant_holiday_instance.is_working_day = calendar_data['iwd']
                            plant_holiday_instance.day_of_week = calendar_data['dow']
                            plant_holiday_instance.holiday_start_date = calendar_data['sd']
                            plant_holiday_instance.holiday_end_date = calendar_data['ed']
                            plant_holiday_instance.description = calendar_data['dsc']
                            plant_holiday_instance.repeat_duration_in_weeks = calendar_data['rd']
                            plant_holiday_instance.repeatation_bucket = calendar_data['rb']
                            plant_holiday_records_to_update.append(plant_holiday_instance)
                    else:
                        ccr_instance = ccr_instances.filter(ccr_id = calendar_data['ccr']).first()
                        plant_instance = plant_instances.filter(plant_id = calendar_data['pl']).first()
                        calendar_data_to_create.append(
                            PlantHolidayList(
                                is_week_day=calendar_data['iwkd'],
                                day_of_week=calendar_data['dow'],
                                holiday_start_date=calendar_data['sd'],
                                holiday_end_date=calendar_data['ed'],
                                is_working_day=calendar_data['iwd'],
                                description=calendar_data['dsc'],
                                repeatation_bucket=calendar_data['rb'],
                                repeat_duration_in_weeks=calendar_data['rd'],
                                ccr=ccr_instance,
                                plant=plant_instance
                            )
                        )
                        new_holiday_data_id += 1

                    task.is_approved = True
                    task.status = task_action_status_instance_Approved
                                        
                else:
                    task.is_approved = False
                    task.status = task_action_status_instance_Rejected
                calendar_master_tasks_to_update.append(task)

            fields_to_update_plant_holiday_list = {'is_week_day',
                                                   'is_working_day',
                                                   'day_of_week',
                                                   'holiday_start_date',
                                                   'holiday_end_date',
                                                   'description',
                                                   'repeat_duration_in_weeks',
                                                   'repeatation_bucket'
                                                   }
            fields_to_update_calendar_tasks = {'is_approved',
                                               'approver_id',
                                               'approver_name',
                                               'status',
                                               'approved_on',
                                               'comments'
                                               }
            logger.info('collected new calendar tasks to be added')

            #update task Instance
            task_instances = TaskInstances.objects.filter(task_id = task_id, id = task_instance_id, master_mapper_id = master_mapper_id)
            for task in task_instances:
                if len(calendar_master_tasks) == approved_record_count:
                    task.task_status = task_action_status_instance_Approved
                elif 0 == approved_record_count:
                    task.task_status = task_action_status_instance_Rejected
                else:
                    task.task_status = task_action_status_instance_Partially_Approved
            logger.info('Fetched task instance to be updated and assigned task status')

            with transaction.atomic():
                TaskInstances.objects.bulk_update(task_instances, ['task_status'])
                TaskCalendarMaster.objects.bulk_update(calendar_master_tasks_to_update, fields_to_update_calendar_tasks)
                if len(calendar_data_to_create) > 0:
                    PlantHolidayList.objects.bulk_create(calendar_data_to_create)
                if len(plant_holiday_records_to_update) > 0:
                    PlantHolidayList.objects.bulk_update(plant_holiday_records_to_update, fields_to_update_plant_holiday_list)
                if len(plant_holiday_records_to_delete) > 0:
                    PlantHolidayList.objects.bulk_update(plant_holiday_records_to_delete,['is_valid'])
            logger.info('Added calendar/ holiday data to PlantHolidayList table')

            return api_response(msg='Calendar data added successfully to PlantHolidayList', status_code=status.HTTP_200_OK)
           
        except Exception as ex:
            logger.error(f"Exception occurred in AddCalendarMasterView: {str(ex)}")
            return api_response(error=f"Exception occurred in AddCalendarMasterView : {str(ex)}", status_code=status.HTTP_400_BAD_REQUEST)

class SaveCalendarMasterDraftView(APIView):
    @swagger_auto_schema(
        operation_description="Save Calendar Master  draft for Master Mgmt UI",
        request_body=openapi.Schema(
            type=openapi.TYPE_ARRAY,
            items=openapi.Schema(
                type=openapi.TYPE_OBJECT,
                properties={
                    'mid': openapi.Schema(type=openapi.TYPE_INTEGER, description='Master Id'), #504
                    'unm': openapi.Schema(type=openapi.TYPE_STRING, description='User name'),
                    'uid': openapi.Schema(type=openapi.TYPE_STRING, description='User Id'),
                    'at': openapi.Schema(type=openapi.TYPE_STRING, description='Action Type'), #Add / Modify
                    'cData':  openapi.Schema(
                        type=openapi.TYPE_ARRAY,
                        items=openapi.Schema(
                            type=openapi.TYPE_OBJECT,
                            properties={
                                'iwkd': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is Week Day'),
                                'dow': openapi.Schema(type=openapi.TYPE_STRING, description='Day of week'),
                                'sd': openapi.Schema(type=openapi.TYPE_STRING, description='Holiday Start date'),
                                'ed': openapi.Schema(type=openapi.TYPE_STRING, description='Holiday end date'),
                                'iwd': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is Working Day'),
                                'dsc': openapi.Schema(type=openapi.TYPE_STRING, description='Holiday Description'),
                                'ccr': openapi.Schema(type=openapi.TYPE_INTEGER, description='CCR Id'),
                                'pl': openapi.Schema(type=openapi.TYPE_INTEGER, description='Plant Id'),
                                'rb': openapi.Schema(type=openapi.TYPE_STRING, description='Repeatation Buckect Weekly/Monthly'),
                                'rd': openapi.Schema(type=openapi.TYPE_INTEGER, description='Repeatation Duration in Weeks'),
                                'err' : openapi.Schema(type=openapi.TYPE_STRING, description='Error'),
                                'iu': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is existing data updated'),
                                'id': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is existing data deleted'),
                                'hlid': openapi.Schema(type=openapi.TYPE_INTEGER, description='Holiday List table Id'),
                            },
                            required=['iwkd', 'dow', 'sd', 'ed', 'iwd', 'dsc', 'ccr', 'pl', 'rb', 'rd', 'err','iu', 'id', 'hlid']
                        )
                    )
                },
                required=['mid', 'unm', 'uid', 'at', 'cData']
            )
        ),
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )

    def put(self, request):
        try:
            # read data sent in parameters
            for data in request.data:
                user_name = data.get('unm')
                user_id = data.get('uid')
                param_master_id = data.get('mid')
                action_type = data.get('at')
                calendar_data_to_be_added = data.get('cData', [])
            logger.info('Read parameters for API')
         
            # read MDM confog data
            master_mapper_data = MasterMapper.objects.filter(is_valid = True, master_id = param_master_id).values('id','master_name','display_name').first()
            # master_mapper_id = master_mapper_data['id']
            logger.info('Fetched Master Mapper data')

            # get master mapper instance
            master_mapper_instance = MasterMapper.objects.filter(is_valid = True, master_id = param_master_id)[0]
            logger.info('Fetched Master Mapper instance')

            #get current date time
            date_time = datetime.now().strftime("%Y%m%d%H%M%S")
            new_draft_id = user_id +'_'+ date_time
            logger.info('Current date time is assigned to a variable')

            #get action type instance
            action_type_instance = TaskActionTypeMaster.objects.filter(action_type_desc=action_type)[0]
            logger.info('Fetched action type instance')

            ccr_instances = CCRMaster.objects.filter(is_valid = True)
            logger.info('Fetched all valid CCR Group instances')
            plant_instances = PlantMaster.objects.filter(is_valid = True)
            logger.info('Fetched all valid Plant instances')

            with transaction.atomic():
                DraftInstances.objects.create(
                    draft_id=new_draft_id,
                    action_type=action_type_instance,
                    user_name=user_name,
                    user_id=user_id,
                    created_on=datetime.now(),
                    last_modified_on=datetime.now(),
                    search_keys=master_mapper_data['display_name'],
                    master_mapper=master_mapper_instance,
                )
                 # create draft Calendar data instances
                new_row_id = 1
                calendar_draft_data_instances = []
                plant_holiday_instance = None
                for calendar_data in calendar_data_to_be_added:
                        ccr_instance = ccr_instances.filter(ccr_id=calendar_data['ccr']).first()
                        plant_instance = plant_instances.filter(plant_id=calendar_data['pl']).first()
                        if calendar_data['hlid'] is not None:
                            plant_holiday_instance = PlantHolidayList.objects.filter(id = calendar_data['hlid']).first()
                        calendar_draft_data_instance = CalendarMasterDraft(
                            row_id=new_row_id,
                            is_week_day=calendar_data['iwkd'],
                            day_of_week=calendar_data['dow'],
                            holiday_start_date=calendar_data['sd'],
                            holiday_end_date=calendar_data['ed'],
                            is_working_day=calendar_data['iwd'],
                            description=calendar_data['dsc'],
                            repeatation_bucket=calendar_data['rb'],
                            repeat_duration_in_weeks=calendar_data['rd'],
                            ccr=ccr_instance,
                            plant=plant_instance,
                            draft_instance_id=new_draft_id,
                            error=calendar_data['err'],
                            is_updated = calendar_data['iu'],
                            is_deleted = calendar_data['id'],
                            plant_holiday = plant_holiday_instance
                        )
                        calendar_draft_data_instances.append(calendar_draft_data_instance)
                        new_row_id += 1
                CalendarMasterDraft.objects.bulk_create(calendar_draft_data_instances)
            logger.info('Draft instance and calendar data draft created')

            return api_response(msg='Calendar data Draft saved successfully', status_code=status.HTTP_200_OK)

        except Exception as e:
            logger.error(f"Exception occurred SaveCalendarMasterDraftView: {str(e)}")
            return api_response(error=str(e), status_code=status.HTTP_400_BAD_REQUEST)

class GetCalendarMasterDraftView(APIView):
    pagination = CustomPagination
    @swagger_auto_schema(
        operation_description="Get Calenedar Master Draft for Master Management UI",
        manual_parameters=[
            openapi.Parameter('did', openapi.IN_QUERY, description="Draft Id", type=openapi.TYPE_STRING),
            openapi.Parameter('mid', openapi.IN_QUERY, description="Master Id", type=openapi.TYPE_INTEGER) #2
        ],
         responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No data Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )

    def get(self, request):
        try:
            logger.info("Get Calendar Master draft data for Master Management UI started")    
            calendar_draft_id =  request.GET.get('did')

            #get calendar draft data
            calendar_draft_data = CalendarMasterDraft.objects.filter(draft_instance_id=calendar_draft_id).prefetch_related('ccr').prefetch_related('plant').values(
                'row_id', 'is_week_day', 'day_of_week', 'holiday_start_date', 'holiday_end_date', 'is_working_day', 'description',
                'ccr_id', 'ccr__ccr_name', 'plant_id', 'plant__plant_name', 'repeatation_bucket', 'repeat_duration_in_weeks'
                ,'draft_instance_id', 'error')
            logger.info('Fetched calendar draft data')

            #create response data
            response_data = []
            for calendar_data in calendar_draft_data:
                row = {
                    'rid': calendar_data['row_id'],
                    'iwkd': calendar_data['is_week_day'],
                    'dow': calendar_data['day_of_week'],
                    'sd': calendar_data['holiday_start_date'],
                    'ed': calendar_data['holiday_end_date'],
                    'iwd': calendar_data['is_working_day'],
                    'dsc': calendar_data['description'],
                    'rb': calendar_data['repeatation_bucket'],
                    'rd': calendar_data['repeat_duration_in_weeks'],
                    'ccr': calendar_data['ccr_id'],
                    'cnm': calendar_data['ccr__ccr_name'],
                    'pl': calendar_data['plant_id'],
                    'pnm': calendar_data['plant__plant_name'],
                    'did': calendar_data['draft_instance_id'],
                    'err': calendar_data['error']
                }
                response_data.append(row)
            logger.info("Response data created")

            paginator = CustomPagination()
            paginated_response_data = paginator.paginate_queryset(response_data, request)

            return paginator.get_paginated_response(paginated_response_data, msg="Calendar draft data fetched successfully", status_code=status.HTTP_200_OK)

        except Exception as ex:
            logger.error(f"Exception occurred in GetCalendarMasterDraftView: {str(ex)}")
            return api_response(error=f"Object does not exist: {str(ex)}", status_code=status.HTTP_400_BAD_REQUEST)

class UpdateCalendarMasterDraftView(APIView):
    @swagger_auto_schema(
        operation_description="Update Calendar Master Draft for Master Mgmt UI",
        request_body=openapi.Schema(
            type=openapi.TYPE_ARRAY,
            items=openapi.Schema(
                type=openapi.TYPE_OBJECT,
                properties={
                    'did': openapi.Schema(type=openapi.TYPE_STRING, description='Draft instance id'),
                    'cData':  openapi.Schema(
                        type=openapi.TYPE_ARRAY,
                        items=openapi.Schema(
                            type=openapi.TYPE_OBJECT,
                            properties={
                                'rid': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Row Id of Particular Instance'),
                                'iwkd': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is Week Day'),
                                'dow': openapi.Schema(type=openapi.TYPE_STRING, description='Day of week'),
                                'sd': openapi.Schema(type=openapi.TYPE_STRING, description='Holiday Start date'),
                                'ed': openapi.Schema(type=openapi.TYPE_STRING, description='Holiday end date'),
                                'iwd': openapi.Schema(type=openapi.TYPE_BOOLEAN, description='Is Working Day'),
                                'dsc': openapi.Schema(type=openapi.TYPE_STRING, description='Holiday Description'),
                                'ccr': openapi.Schema(type=openapi.TYPE_INTEGER, description='CCR Id'),
                                'pl': openapi.Schema(type=openapi.TYPE_INTEGER, description='Plant Id'),
                                'rb': openapi.Schema(type=openapi.TYPE_STRING, description='Repeatation Buckect Weekly/Monthly'),
                                'rd': openapi.Schema(type=openapi.TYPE_INTEGER, description='Repeatation Duration in Weeks'),
                                'err' : openapi.Schema(type=openapi.TYPE_STRING, description='Error'),
                            },
                            required=['rid','iwkd', 'dow', 'sd', 'ed', 'iwd', 'dsc', 'ccr', 'pl', 'rb', 'rd', 'err']
                        )
                    )
                },
                required=['did', 'cData']
            )
        ),
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )
        
    
    def put(self, request):
        try:
            # this api will update calendar draft saved
            # read data sent in parameters
            for data in request.data:
                draft_instance_id = data.get('did')
                calendar_data_to_be_updated = data.get('cData', [])
            logger.info('Read parameters for API')
         
            draft_instance_to_update =[]
            draft_instance = DraftInstances.objects.filter(draft_id=draft_instance_id).first()
            logger.info('Fetched draft instance to be updated')
            draft_instance.last_modified_on = datetime.now()
            draft_instance_to_update.append(draft_instance)

            plant_instances = PlantMaster.objects.filter(is_valid = True)
            logger.info('Fetched all valid plant instances')
            ccr_instances = CCRMaster.objects.filter(is_valid = True)
            logger.info('Fetched all valid ccr instances')
            calendar_draft_data_instances = CalendarMasterDraft.objects.filter(draft_instance_id=draft_instance_id)
            logger.info('Fetched calendar draft data instances to be updated')

            calendar_draft_instances_to_update = []
            for calendar_data in calendar_data_to_be_updated:
                calendar_draft_instance = calendar_draft_data_instances.filter(row_id = calendar_data['rid']).first()
                calendar_draft_instance.is_week_day = calendar_data['iwkd']
                calendar_draft_instance.day_of_week = calendar_data['dow']
                calendar_draft_instance.holiday_start_date = calendar_data['sd']
                calendar_draft_instance.holiday_end_date = calendar_data['ed']
                calendar_draft_instance.is_working_day = calendar_data['iwd']
                calendar_draft_instance.description = calendar_data['dsc']
                calendar_draft_instance.repeatation_bucket = calendar_data['rb']
                calendar_draft_instance.repeat_duration_in_weeks = calendar_data['rd']
                calendar_draft_instance.ccr = ccr_instances.filter(ccr_id = calendar_data['ccr']).first()
                calendar_draft_instance.plant = plant_instances.filter(plant_id = calendar_data['pl']).first()
                calendar_draft_instance.error = calendar_data['err']
                calendar_draft_instances_to_update.append(calendar_draft_instance)

            fields_to_update_calendar_draft = {'is_week_day',
                                             'day_of_week',
                                             'holiday_start_date',
                                             'holiday_end_date',
                                             'is_working_day',
                                             'description',
                                             'repeatation_bucket',
                                             'repeat_duration_in_weeks',
                                             'ccr',
                                             'plant',
                                             'error'
                                             }
            with transaction.atomic():
                DraftInstances.objects.bulk_update(draft_instance_to_update, ['last_modified_on'])
                CalendarMasterDraft.objects.bulk_update(calendar_draft_instances_to_update, fields_to_update_calendar_draft)
                logger.info('Updated draft instance and calendar draft data')


            return api_response(msg='Calendar master draft updated successfully', status_code=status.HTTP_200_OK)

        except Exception as e:
            logger.error(f"Exception occurred UpdateCalendarMasterDraftView: {str(e)}")
            return api_response(error=str(e), status_code=status.HTTP_400_BAD_REQUEST)

class GetAllPermission(APIView):
    def get(self, request):
        return api_response({'location' : [{
            "id": 1,
                "location_heirarchy_1": "Dept1",
                "location_heirarchy_2": "",
                "location_heirarchy_3": ""
        }] , 'product' : [{
            "id": 1,
                "product_hierarchy_1": "RM1",
                "product_hierarchy_2": "",
                "product_hierarchy_3": ""
        }]} , msg= "permission data fetched successfully", status_code=status.HTTP_200_OK)

class DeleteDraftView(APIView):
    @swagger_auto_schema(
        operation_description="Delete Buffer Master Draft for Master Mgmt UI",
        request_body=openapi.Schema(
            type=openapi.TYPE_OBJECT,
            properties={
                'did': openapi.Schema(type=openapi.TYPE_STRING, description='Draft Instance Id')
            },
            required=['did']   #'mid',
        ),
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )
        
    
    def put(self, request):
        try:
            # this api will update buffer draft saved
            # read data sent in parameters
            if request.data is not None:
                draft_instance_id = request.data.get('did')
            logger.info('Read parameters for API')

            draft_details = DraftInstances.objects.filter(draft_id=draft_instance_id).prefetch_related('master_mapper').values('draft_id','master_mapper_id','master_mapper__master_name')
            print('draft_details', draft_details)
            with transaction.atomic():
                for draft in draft_details:
                    master_name = draft['master_mapper__master_name'].lower()

                if 'buffer' in master_name:
                    BufferMasterDraft.objects.filter(draft_instance_id=draft_instance_id).delete()                    
                elif 'ccr' in master_name:
                    CCRMasterDraft.objects.filter(draft_instance_id=draft_instance_id).delete()
                elif 'poogi' in master_name:
                    poogi_major_reason_drafts = PoogiMajorReasonDraft.objects.filter(draft_instance_id=draft_instance_id).values('id')
                    poogi_major_reason_draft_id_list =[]
                    for major_instance in poogi_major_reason_drafts:
                        poogi_major_reason_draft_id_list.append(major_instance['id'])
                    PoogiMinorReasonDraft.objects.filter(major_reason_draft_id__in=poogi_major_reason_draft_id_list).delete()
                    PoogiMajorReasonDraft.objects.filter(draft_instance_id=draft_instance_id).delete()
                elif 'calendar' in master_name:
                    CalendarMasterDraft.objects.filter(draft_instance_id=draft_instance_id).delete()

                DraftInstances.objects.filter(draft_id=draft_instance_id).delete()
                logger.info(''+master_name + ' draft and draft instance deleted')

            return api_response(msg= master_name + ' draft deleted successfully', status_code=status.HTTP_200_OK)

        except Exception as e:
            logger.error(f"Exception occurred DeleteBufferMasterDraftView: {str(e)}")
            return api_response(error=str(e), status_code=status.HTTP_400_BAD_REQUEST)

class GetMTOHeadersView(APIView):
    @swagger_auto_schema(
        operation_description="Get all headers for permissions",
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )
    def get(self,request):
        try:
            permission_type = MTOPermissionType.objects.values('type_id','type_name').order_by('sequence')
            logger.info('Fetched MTO Permission Type')
            permission_headers = MTOPermissionHeader.objects.values('mto_permission_type_id','header_id','header_name').order_by('level')
            logger.info('Fetched MTO Permission Headers')
            dict_permission_header = {}
            for type in permission_type:
                permission_header_data = permission_headers.filter(mto_permission_type_id = type['type_id'])
                dict_permission_header[type['type_name']] = []
                for header in permission_header_data:
                   dict_permission_header[type['type_name']].append(header['header_name'])

            logger.info('Created dictionary as output data')   

            return api_response(data= dict_permission_header, msg='MTO Permission Headers fetched successfully', status_code=status.HTTP_200_OK)
        except Exception as ex:
            logger.error(f"Exception occurred while fetching MTO Permission headers: {str(ex)}")
            return api_response(error=str(ex), status_code=status.HTTP_400_BAD_REQUEST)

class GetMTOPermissionDetailsView(APIView):
    @swagger_auto_schema(
        operation_description="Get MTO Permission Details",
        responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No Record Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )
    def get(self, request):
        try:
            # Get MTO Permission Details
            permission_type = MTOPermissionType.objects.values('type_id','type_name').order_by('sequence')
            logger.info('Fetched MTO Permission Type')
            permission_details = MTOPermissionDetails.objects.annotate(id = F('permission_details_id')).values('id','level1','level2','level3','mto_permission_type_id')
            logger.info('Fetched MTO Permission Details')

            response_data = {}
            for type in permission_type:
                response_data[type['type_name']] = []
                if 'order' in type['type_name'].lower():
                    permission_details_for_type = permission_details.filter(mto_permission_type_id = type['type_id']).annotate(product_hierarchy_1 = F('level1'), product_hierarchy_2 = F('level2'), product_hierarchy_3 = F('level3')).values('id','product_hierarchy_1','product_hierarchy_2','product_hierarchy_3')
                else:
                    permission_details_for_type = permission_details.filter(mto_permission_type_id = type['type_id']).annotate(location_heirarchy_1 = F('level1'), location_heirarchy_2 = F('level2'), location_heirarchy_3 = F('level3')).values('id','location_heirarchy_1','location_heirarchy_2','location_heirarchy_3')
                response_data[type['type_name']].append(permission_details_for_type)

            return api_response(data=response_data, msg='MTO permission details fetched successfully', status_code=status.HTTP_200_OK)

        except Exception as ex:
            logger.error(f"Exception occurred while fetching MTO permission details: {str(ex)}")
            return api_response(error=str(ex), status_code=status.HTTP_400_BAD_REQUEST)