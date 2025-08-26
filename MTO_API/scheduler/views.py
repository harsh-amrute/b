from django.shortcuts import render

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from mto_app.models import RunStatusDetails
from .serializers import RunStatusDetailsSerializer

class getLatestRunStatusView(APIView):
    def get(self, request):
        latest_run = RunStatusDetails.objects.prefetch_related('script_runs__script').order_by('-started_at').first()
        if latest_run:
            serializer = RunStatusDetailsSerializer(latest_run)
            return Response(serializer.data, status=status.HTTP_200_OK)
        return Response({"detail": "No run data available."}, status=status.HTTP_404_NOT_FOUND)


