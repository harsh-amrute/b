from django.shortcuts import render
from rest_framework.views import APIView
from rest_framework import status
from .serializers import BufferMasterSerializer, CCRMasterSerializer, DeptMasterSerializer, PlantHolidayListSerializer, UIReportConfigurationsSerializer, PlantMasterSerializer
from .common.commonfunctions import api_response
from drf_yasg.utils import swagger_auto_schema
from drf_yasg import openapi
from django.db.models import F
from .models import *
import logging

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
                openapi.IN_PATH,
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
            openapi.Parameter(
                'reportName',
                openapi.IN_QUERY,
                description="report for which logged in user have saved the settings ",
                type=openapi.TYPE_STRING,
            ),
        ],
    )

    def get(self, request):
        try:
            report_name = request.GET.get('reportName')
            response_data = UserwiseUIReportConfigurations.objects.filter(report_name = report_name).values('columns_settings')
            if response_data:
                logger.info("Fetched userwise UI report configuration data from UserwiseUiReportConfiguration")
                return api_response(data=response_data, msg="UserwiseUiReportConfiguration data fetched successfully", status_code=status.HTTP_200_OK)
            else:
                return api_response(msg="No records found", status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f"Exception occurred at UserwiseUiReportConfiguration: {str(e)}")
            return api_response(error=str(e), status_code=status.HTTP_400_BAD_REQUEST)