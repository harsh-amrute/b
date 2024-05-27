from rest_framework import serializers
from .models import UIReportConfigurations

class UIReportConfigurationsSerializer(serializers.ModelSerializer):
    class Meta:
        model = UIReportConfigurations
        fields = '__all__'
