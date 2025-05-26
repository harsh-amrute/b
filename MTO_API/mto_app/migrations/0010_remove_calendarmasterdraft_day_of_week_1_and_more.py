# Modified Migration: Rename 'day_of_week_1' to 'day_of_week' instead of removing it

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('mto_app', '0009_add_day_of_week_1_to_multiple_tables'),
    ]

    operations = [
        # Remove existing 'day_of_week' fields
        migrations.RemoveField(
            model_name='calendarmasterdraft',
            name='day_of_week',
        ),
        migrations.RemoveField(
            model_name='plantholidaylist',
            name='day_of_week',
        ),
        migrations.RemoveField(
            model_name='plantholidaylistlog',
            name='day_of_week',
        ),
        migrations.RemoveField(
            model_name='taskcalendarmaster',
            name='day_of_week',
        ),

        # Rename 'day_of_week_1' to 'day_of_week'
        migrations.RenameField(
            model_name='calendarmasterdraft',
            old_name='day_of_week_1',
            new_name='day_of_week',
        ),
        migrations.RenameField(
            model_name='plantholidaylist',
            old_name='day_of_week_1',
            new_name='day_of_week',
        ),
        migrations.RenameField(
            model_name='plantholidaylistlog',
            old_name='day_of_week_1',
            new_name='day_of_week',
        ),
        migrations.RenameField(
            model_name='taskcalendarmaster',
            old_name='day_of_week_1',
            new_name='day_of_week',
        ),
    ]
