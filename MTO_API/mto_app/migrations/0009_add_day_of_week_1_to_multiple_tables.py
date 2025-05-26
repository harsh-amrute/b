# mto_app/migrations/0009_add_day_of_week_fields.py
from django.db import migrations, models

def populate_day_of_week_1(apps, schema_editor):
    def convert_day_of_week(day_of_week_value):
        if not day_of_week_value:
            return []
        days = [d.strip() for d in day_of_week_value.split(',') if d.strip()]
        return [{"id": idx, "mn": "", "md": d} for idx, d in enumerate(days)]

    table_model_names = [
        'CalendarMasterDraft',
        'PlantHolidayList',
        'PlantHolidayListLog',
        'TaskCalendarMaster',
    ]

    for model_name in table_model_names:
        Model = apps.get_model('mto_app', model_name)
        for obj in Model.objects.all():
            obj.day_of_week_1 = convert_day_of_week(getattr(obj, 'day_of_week', ''))
            obj.save(update_fields=['day_of_week_1'])

class Migration(migrations.Migration):

    dependencies = [
        ('mto_app', '0008_uireportconfigurations_data_type'),
    ]

    operations = [
        migrations.AddField(
            model_name='CalendarMasterDraft',
            name='day_of_week_1',
            field=models.JSONField(default=list, null=True, blank=True),
        ),
        migrations.AddField(
            model_name='PlantHolidayList',
            name='day_of_week_1',
            field=models.JSONField(default=list, null=True, blank=True),
        ),
        migrations.AddField(
            model_name='PlantHolidayListLog',
            name='day_of_week_1',
            field=models.JSONField(default=list, null=True, blank=True),
        ),
        migrations.AddField(
            model_name='TaskCalendarMaster',
            name='day_of_week_1',
            field=models.JSONField(default=list, null=True, blank=True),
        ),
        migrations.AlterField(
            model_name='CalendarMasterDraft',
            name='day_of_week',
            field=models.CharField(max_length=200, null=True, blank=True),
        ),
        migrations.AlterField(
            model_name='PlantHolidayList',
            name='day_of_week',
            field=models.CharField(max_length=200, null=True, blank=True),
        ),
        migrations.AlterField(
            model_name='PlantHolidayListLog',
            name='day_of_week',
            field=models.CharField(max_length=200, null=True, blank=True),
        ),
        migrations.AlterField(
            model_name='TaskCalendarMaster',
            name='day_of_week',
            field=models.CharField(max_length=200, null=True, blank=True),
        ),
        migrations.RunPython(populate_day_of_week_1),
    ]
