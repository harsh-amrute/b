from django.shortcuts import render
from rest_framework.views import APIView
from rest_framework import status
from .models import UIReportConfigurations
from .serializers import UIReportConfigurationsSerializer
from .common.commonfunctions import api_response
from drf_yasg.utils import swagger_auto_schema
from drf_yasg import openapi


# Get API to fetch reposts based on report name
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
            report_name = request.GET.get('report_name')
            report_config = UIReportConfigurations.objects.filter(reportName=report_name)
            if report_config.exists():
                serializer = UIReportConfigurationsSerializer(report_config, many=True)
                return api_response(data=serializer.data, msg="Report Configuration fetched successfully", status_code=status.HTTP_200_OK)
            else:
                return api_response(msg="No records found", status_code=status.HTTP_200_OK)
        except Exception as e:
            return api_response(error=str(e), status_code=status.HTTP_400_BAD_REQUEST)
