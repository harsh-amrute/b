from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('mto_app', '0011_calendarmasterdraft_ccr_array_and_more'),
    ]

    operations = [
        # Remove old ccr field first
        migrations.RemoveField(
            model_name='calendarmasterdraft',
            name='ccr',
        ),
        migrations.RemoveField(
            model_name='plantholidaylist',
            name='ccr',
        ),
        migrations.RemoveField(
            model_name='plantholidaylistlog',
            name='ccr',
        ),
        migrations.RemoveField(
            model_name='taskcalendarmaster',
            name='ccr',
        ),

        # Then rename ccr_array to ccr_id
        migrations.RenameField(
            model_name='calendarmasterdraft',
            old_name='ccr_array',
            new_name='ccr_id',
        ),
        migrations.RenameField(
            model_name='plantholidaylist',
            old_name='ccr_array',
            new_name='ccr_id',
        ),
        migrations.RenameField(
            model_name='plantholidaylistlog',
            old_name='ccr_array',
            new_name='ccr_id',
        ),
        migrations.RenameField(
            model_name='taskcalendarmaster',
            old_name='ccr_array',
            new_name='ccr_id',
        ),
    ]
