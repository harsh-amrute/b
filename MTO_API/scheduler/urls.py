
from django.urls import path
from scheduler.views import *

urlpatterns = [
     ########################################### Scheduler's urls ######################################################
    path('getLatestRunStatus/', getLatestRunStatusView.as_view(), name='latest-run-status'),
    path('getFileConfiguration/', getFileConfigurationView.as_view(), name='file configuration details'),
    path('getSchedularFileOnDownload/', getSchedularFileOnDownloadView.as_view(), name='download schedular file on download click'),
    path('SaveSchedulerInputFileOnUpload/', SaveSchedulerInputFileOnUploadView.as_view(), name='upload schedular file on upload click'),
    path('getErrorLogFile/', getErrorLogFileView.as_view(), name='download error file when run failed'),
    path('startSchedulerRun/', StartSchedulerRunView.as_view(), name='start scheduler run'),
    path('getSchedulerRunResultJson/', getSchedulerRunResultJsonView.as_view(), name='get scheduler run result on successful scheduler run'),
    path('getSchedulerStatus/', getSchedulerRunStatusView.as_view(), name='get scheduler run status')
]