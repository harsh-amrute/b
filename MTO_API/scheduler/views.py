from django.shortcuts import render

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from mto_app.models import RunStatusDetails
from .serializers import RunStatusDetailsSerializer
import logging
from mto_app.common.commonfunctions import (api_response,)

logger = logging.getLogger(__name__)

class getLatestRunStatusView(APIView):
    def get(self, request):
        try:
            latest_run = RunStatusDetails.objects.prefetch_related('script_runs__script').order_by('-started_at').first()
            if latest_run:
                serializer = RunStatusDetailsSerializer(latest_run)
                return api_response(data=serializer.data, msg="latest run status fetched successfully", status_code=status.HTTP_200_OK)
            return api_response(msg={"detail": "No run data available."}, status_code=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            logger.info(f'An Exception has occurred in get latest run status due to {str(e)}')
            return api_response(msg=f'An Exception has occurred in get latest run status API due to {str(e)}', status_code=status.HTTP_400_BAD_REQUEST)


