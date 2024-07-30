from django.shortcuts import render
from rest_framework.views import APIView
from rest_framework import status
from .serializers import BufferMasterSerializer, CCRMasterSerializer, DeptMasterSerializer, PlantHolidayListSerializer, UIReportConfigurationsSerializer, PlantMasterSerializer,UserwiseUIReportConfigurationsSerializer
from .common.commonfunctions import api_response
from drf_yasg.utils import swagger_auto_schema
from drf_yasg import openapi
from django.db.models import F
from .models import *
import logging
import datetime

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
        ],
    )

    def get(self, request):
        try:
            rep_name = request.GET.get('report_name')
            report_config = UIReportConfigurations.objects.filter(report_name=rep_name).values()
            if report_config.exists():
                result = [
                    {
                        "cc":item['col_code'],
                        "cp":item['col_position'],
                        "hd":item['header'],
                        "v":item['visible'],
                        "cla":item['cell_alignment'],
                        "scc":item['short_col_code'],
                    }
                    for item in report_config
                ]
                return api_response(data=result, msg="Report Configuration fetched successfully", status_code=status.HTTP_200_OK)
            else:
                return api_response(msg="No records found", status_code=status.HTTP_200_OK)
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
            ccr_data = CCRMaster.objects.all()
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
            plant_data = PlantMaster.objects.all()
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
            buffer_data = BufferMaster.objects.all()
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
            dept_data = DeptMaster.objects.all()
            serializer = DeptMasterSerializer(dept_data, many=True)
            if serializer.data:
                logger.info("Fetched buffer data from DeptMaster")
                return api_response(data=serializer.data, msg="DeptMaster data fetched successfully", status_code=status.HTTP_200_OK)
            else:
                return api_response(msg="No records found", status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f"Exception occurred at DeptMasterView: {str(e)}")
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
            date = RunDateTime.objects.latest('run_date')
            response_data = str(date.run_date)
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
                UserwiseUIReportConfigurations.objects.create(user_name = user_name, report_name_id = report_name_id, columns_settings = column_setting, updated_on = datetime.datetime.utcnow())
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
            ccr_group_data = CCRGroupMaster.objects.all().prefetch_related('Master_CCRGroup')
            ccr_group_master_dict = {}
            for data in ccr_group_data:
                if data.ccr_group_name not in ccr_group_master_dict:
                    ccr_group_master_dict[data.ccr_group_name] = {
                        'ccr_group_code' : data.ccr_group_code,
                        'ccr_group_id' : data.ccr_group_id,
                        'ccrs' : []
                    }
                for ccr in data.Master_CCRGroup.all():
                    ccr_info = {
                        'ccr_id': ccr.ccr_id,
                        'ccr_code': ccr.ccr_code,
                        'ccr_name': ccr.ccr_name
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