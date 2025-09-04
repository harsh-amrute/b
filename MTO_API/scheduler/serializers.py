from rest_framework import serializers
from mto_app.models import RunStatusDetails, ScriptExecutionStatus, FileRequirement, SchedulerInputFiles

class RunStatusDetailsSerializer(serializers.ModelSerializer):
    progress = serializers.SerializerMethodField()
    current_step = serializers.SerializerMethodField()

    class Meta:
        model = RunStatusDetails
        fields = [
            'run_id',
            'status',
            'triggered_by_username',
            'started_at',
            'ended_at',
            'progress',
            'current_step',
        ]

    def get_progress(self, obj):
        script_runs = obj.script_runs.all()
        if not script_runs.exists():
            return "0%"

        total = sum([s.progress_percent for s in script_runs])
        percent = min(int(total), 100)
        return f"{percent}%"

    def get_current_step(self, obj):
        running_script = obj.script_runs.filter(status='RUNNING').order_by('script__order').first()
        if running_script:
            return running_script.script.name
        return "No script running"

class FileDetailSerializer(serializers.Serializer):
    file_name = serializers.CharField()
    last_updated = serializers.DateTimeField()
    uploaded_by = serializers.CharField()
    file_from = serializers.CharField()  # UI/FTP/DB, taken from FileRequirement
    expected_extension = serializers.CharField()

class SchedulerInputFilesSerializer(serializers.ModelSerializer):
    class Meta:
        model = SchedulerInputFiles
        exclude = ['id']