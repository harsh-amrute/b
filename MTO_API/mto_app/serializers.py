from rest_framework import serializers
from .models import CCRMaster, PlantMaster, UIReportConfigurations

class UIReportConfigurationsSerializer(serializers.ModelSerializer):
    class Meta:
        model = UIReportConfigurations
        fields = '__all__'

class PlantMasterSerializer(serializers.ModelSerializer):
    class Meta:
        model = PlantMaster
        fields = '__all__'

class CCRMasterSerializer(serializers.ModelSerializer):
    plant_name = serializers.SerializerMethodField()
    ccr_group_name = serializers.SerializerMethodField()

    class Meta:
        model = CCRMaster
        fields = '__all__'

    def get_plant_name(self, obj):
        return obj.plant.plant_name if obj.plant else None
    
    def get_ccr_group_name(self, obj):
        return obj.ccr_group.ccr_group_name if obj.ccr_group else None