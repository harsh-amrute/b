from django.shortcuts import render

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from mto_app.models import RunStatusDetails, SchedulerInputFiles, FileRequirement
from .serializers import RunStatusDetailsSerializer, FileDetailSerializer
import logging
from django.http import FileResponse
from django.utils.encoding import iri_to_uri
import mimetypes
from pathlib import Path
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


class getFileConfigurationView(APIView):
    def get(self, request):
        try:
            client_id = request.query_params.get("client_id")

            if not client_id:
                return api_response(
                    msg={"detail": "client_id query param is required"},
                    status_code=status.HTTP_400_BAD_REQUEST
                )

            # Build lookup: {name: (source, expected_extension)}
            requirements_qs = FileRequirement.objects.filter(client_id=client_id).values(
                "name", "source", "expected_extension"
            )
            requirement_map = {
                r["name"]: {
                    "file_from": r["source"],
                    "expected_extension": r["expected_extension"]
                }
                for r in requirements_qs
            }

            input_qs = SchedulerInputFiles.objects.values(
                "file_name", "uploaded_at", "uploaded_by_username"
            ).order_by("-uploaded_at")

            results = []
            unmatched = []

            for rec in input_qs:
                file_name = rec["file_name"]
                match = requirement_map.get(file_name)

                if match:
                    results.append({
                        "file_name": file_name,
                        "last_updated": rec["uploaded_at"],
                        "uploaded_by": rec["uploaded_by_username"],
                        "file_from": match["file_from"],
                        "expected_extension": match["expected_extension"]
                    })
                else:
                    unmatched.append({
                        "file_name": file_name,
                        "reason": "No matching file in FileRequirement for this client"
                    })

            if unmatched:
                return api_response(
                    msg={
                        "detail": "Unmatched files found",
                        "unmatched": unmatched
                    },
                    status_code=status.HTTP_400_BAD_REQUEST
                )

            if not results:
                return api_response(
                    msg={"detail": "No matching file data found for the provided client_id"},
                    status_code=status.HTTP_404_NOT_FOUND
                )

            serializer = FileDetailSerializer(results, many=True)

            msg = "File configuration fetched successfully"
            if unmatched:
                msg = {
                    "detail": "File configuration fetched with some unmatched records skipped",
                    "skipped": unmatched
                }

            return api_response(data=serializer.data, msg=msg, status_code=status.HTTP_200_OK)

        except Exception as e:
            logger.info(f"Exception in File configuration API: {str(e)}")
            return api_response(
                msg=f"An error occurred in File configuration API: {str(e)}",
                status_code=status.HTTP_400_BAD_REQUEST
            )

class getSchedularFileOnDownloadView(APIView):
    def get(self, request):
        file_name = request.query_params.get("file_name")
        if not file_name:
            return api_response(msg="Missing 'file_name' query parameter", status_code=status.HTTP_400_BAD_REQUEST)

        if any(part in file_name for part in ["..", "/", "\\"]):
            return api_response(msg="Invalid file_name", status_code=status.HTTP_400_BAD_REQUEST)

        try:
            record = SchedulerInputFiles.objects.filter(file_name=file_name).order_by("-uploaded_at").first()
            if not record:
                return api_response(msg=f"No record found for file_name '{file_name}'", status_code=status.HTTP_404_NOT_FOUND)

            input_folder = Path(record.input_folder).resolve()
            resolved_filename = record.resolved_filename or file_name
            file_path = (input_folder / resolved_filename).resolve()

            if not str(file_path).startswith(str(input_folder)):
                return api_response(msg="Resolved path is outside allowed folder", status_code=status.HTTP_400_BAD_REQUEST)

            if not file_path.exists() or not file_path.is_file():
                return api_response(
                    msg="File not found",
                    data={"expected_path": str(file_path)},
                    status_code=status.HTTP_404_NOT_FOUND
                )

            # Check if file is blank (zero bytes)
            is_blank = file_path.stat().st_size == 0

            content_type, _ = mimetypes.guess_type(file_path.name)
            content_type = content_type or "application/octet-stream"

            response = FileResponse(open(file_path, "rb"), content_type=content_type, as_attachment=True)
            response["Content-Disposition"] = f'attachment; filename="{iri_to_uri(file_path.name)}"'

            # Add custom header to indicate blank file
            if is_blank:
                response["X-File-Status"] = "Blank file"
            else:
                response["X-File-Status"] = "File contains data"

            return response

        except Exception as e:
            return api_response(msg=f" in Scheduler file download API Error: {str(e)}", status_code=status.HTTP_500_INTERNAL_SERVER_ERROR)