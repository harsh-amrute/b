import logging
from django.core.management.base import BaseCommand
from django.db import transaction
from mto_app.models import MDMConfiguration, MasterMapper, TaskActionStatusMaster, TaskActionTypeMaster, CloseTypeMaster

logger = logging.getLogger(__name__)

class Command(BaseCommand):
    help = 'Seeds MasterMapper and MDMConfiguration tables with full sync detection.'

    def handle(self, *args, **kwargs):
        try:
            with transaction.atomic():
                if self.check_seeding_status():
                    return

                self.stdout.write(self.style.SUCCESS("Starting seeding process..."))
                
                self.seed_master_mapper()
                self.seed_mdm_configuration()
                self.seed_task_action_status_master()
                self.seed_task_action_type_master()
                self.seed_close_type_master()

                self.stdout.write(self.style.SUCCESS("Seeding process completed."))

        except Exception as e:
            self.stdout.write(self.style.ERROR(f"Seeding failed. Rolled back all changes. Error: {str(e)}"))

    def check_seeding_status(self):
        """Check if seeding has already been performed"""
        # Count existing entries
        total = sum([
            MasterMapper.objects.count(),
            MDMConfiguration.objects.count(),
            TaskActionStatusMaster.objects.count(),
            TaskActionTypeMaster.objects.count(),
            CloseTypeMaster.objects.count()
        ])

        if total > 0:
            self.stdout.write(
                self.style.WARNING(
                    f'Seeding appears to have been performed already. Found {total} total seeded entries.'
                )
            )
            if not self.confirm_proceed():
                self.stdout.write(self.style.SUCCESS('Seeding cancelled by user.'))
                return True

        return False

    def confirm_proceed(self):
        """Ask user for confirmation to proceed with updates"""
        try:
            response = input('Do you want to proceed anyway? (y/N): ').lower().strip()
            return response in ['y', 'yes']
        except (EOFError, KeyboardInterrupt):
            return False

    def seed_master_mapper(self):
        """Seed the MasterMapper data - only update when values actually change"""
        logger.info("Seeding MasterMapper...")
        
        created_count = 0
        updated_count = 0
        skipped_count = 0
        
        data = [
            {'master_id': 501, 'master_name': 'Buffer Master', 'display_name': 'Buffer', 'is_valid': True},
            {'master_id': 502, 'master_name': 'CCR Master', 'display_name': 'CCR', 'is_valid': True},
            {'master_id': 503, 'master_name': 'POOGI Reason Master', 'display_name': 'POOGI Reasons', 'is_valid': True},
            {'master_id': 504, 'master_name': 'Calendar', 'display_name': 'Calendar', 'is_valid': True}
        ]

        for item in data:
            # Check if record exists first
            try:
                existing_mapper = MasterMapper.objects.get(master_id=item['master_id'])
                # existing_mapper = MasterMapper.objects.get(id=item['id'])

                # Compare existing values with new values to check if update is needed
                needs_update = False
                changes = []
                
                # Define the fields to compare
                fields_to_check = {
                    'master_name': item.get('master_name', ''),
                    'display_name': item.get('display_name', ''),
                    'is_valid': item.get('is_valid', True),
                }
                
                # Check each field for changes
                for field, new_value in fields_to_check.items():
                    current_value = getattr(existing_mapper, field)
                    
                    # Normalize string fields
                    if isinstance(current_value, str):
                        current_value = current_value.strip()
                    if isinstance(new_value, str):
                        new_value = new_value.strip()

                    # Normalize boolean/int values ---
                    if isinstance(current_value, bool) or isinstance(new_value, bool):
                        current_value = bool(current_value)
                        new_value = bool(new_value)
                    if isinstance(current_value, int) and isinstance(new_value, bool):
                        new_value = int(new_value)
                    if isinstance(new_value, int) and isinstance(current_value, bool):
                        current_value = int(current_value)
                    
                    # Compare after normalization
                    if current_value != new_value:
                        needs_update = True
                        changes.append(f"{field}: '{current_value}' → '{new_value}'")
                        setattr(existing_mapper, field, new_value)
                
                if needs_update:
                    existing_mapper.save()
                    updated_count += 1
                    logger.info(f'  Updated MasterMapper: {existing_mapper.master_name} (ID: {existing_mapper.id})')
                    for change in changes:
                        self.stdout.write(f'    - {change}')
                else:
                    # Record exists and no changes needed
                    skipped_count += 1
                    logger.info(f'  Skipped MasterMapper: {existing_mapper.master_name} (ID: {existing_mapper.id}) - no changes needed')
                    
            except MasterMapper.DoesNotExist:
                # Create new record only if it doesn't exist
                MasterMapper.objects.create(
                    # id=item['id'],
                    master_id=item['master_id'],
                    master_name=item['master_name'],
                    display_name=item['display_name'],
                    is_valid=item['is_valid']
                )
                                
                created_count += 1
                self.stdout.write(
                    f'  Created MasterMapper: {item["master_name"]} (ID: {item["id"]})'
                )
        
        # Show summary statistics
        self.stdout.write(
            self.style.SUCCESS(
                f'MasterMapper: {created_count} created, {updated_count} updated, {skipped_count} skipped (no changes)'
            )
        )

    def seed_mdm_configuration(self):
            """Seed the MDMConfiguration data - only update when values actually change"""
            logger.info("Seeding MDMConfiguration...")
            
            created_count = 0
            updated_count = 0
            skipped_count = 0
            
            data = [
                {'display_name': 'Buffer Id', 'col_code': 'bid', 'table_field': 'buffer_id', 'col_position': 1, 'visible': False, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'number', 'header': 'Buffer Id', 'master_mapper_id': 1},
                {'display_name': 'Buffer Code', 'col_code': 'bcd', 'table_field': 'buffer_code', 'col_position': 2, 'visible': True, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'string', 'header': 'Buffer Code', 'master_mapper_id': 1},
                {'display_name': 'Buffer Description', 'col_code': 'bd', 'table_field': 'buffer_desc', 'col_position': 3, 'visible': True, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'string', 'header': 'Buffer Description', 'master_mapper_id': 1},
                {'display_name': 'Buffer Size', 'col_code': 'bsz', 'table_field': 'buffer_size', 'col_position': 4, 'visible': True, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'number', 'header': 'Buffer Size', 'master_mapper_id': 1},
                {'display_name': 'SLT', 'col_code': 'slt', 'table_field': 'SLT', 'col_position': 5, 'visible': True, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'number', 'header': 'SLT', 'master_mapper_id': 1},
                {'display_name': 'MLT', 'col_code': 'mlt', 'table_field': 'MLT', 'col_position': 6, 'visible': True, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'number', 'header': 'MLT', 'master_mapper_id': 1},
                {'display_name': 'Is Blue', 'col_code': 'ib', 'table_field': 'is_blue', 'col_position': 7, 'visible': True, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'number', 'header': 'Is Blue', 'master_mapper_id': 1},
                {'display_name': 'Buffer Type', 'col_code': 'bt', 'table_field': 'buffer_type_id', 'col_position': 8, 'visible': True, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'number', 'header': 'Buffer Type', 'master_mapper_id': 1},
                {'display_name': 'Buffer Type Name', 'col_code': 'btype', 'table_field': 'buffer_type', 'col_position': 9, 'visible': False, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'string', 'header': 'Buffer Type Name', 'master_mapper_id': 1},
                {'display_name': 'Is Active', 'col_code': 'iv', 'table_field': 'is_valid', 'col_position': 10, 'visible': True, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'number', 'header': 'Is Active', 'master_mapper_id': 1},
                {'display_name': 'CCR Id', 'col_code': 'cid', 'table_field': 'ccr_id', 'col_position': 1, 'visible': False, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'number', 'header': 'CCR Id', 'master_mapper_id': 2},
                {'display_name': 'CCR Code', 'col_code': 'ccd', 'table_field': 'ccr_code', 'col_position': 2, 'visible': True, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'string', 'header': 'CCR Code', 'master_mapper_id': 2},
                {'display_name': 'CCR Name', 'col_code': 'cnm', 'table_field': 'ccr_name', 'col_position': 3, 'visible': True, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'string', 'header': 'CCR Name', 'master_mapper_id': 2},
                {'display_name': 'Capacity Per Day', 'col_code': 'cpd', 'table_field': 'capacity_per_day', 'col_position': 4, 'visible': True, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'number', 'header': 'Capacity Per Day', 'master_mapper_id': 2},
                {'display_name': 'Working Hrs Per Day', 'col_code': 'whpd', 'table_field': 'working_hours_per_day', 'col_position': 5, 'visible': True, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'number', 'header': 'Working Hrs Per Day', 'master_mapper_id': 2},
                {'display_name': 'Scheduling Horizon', 'col_code': 'sh', 'table_field': 'schedule_horizon', 'col_position': 6, 'visible': True, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'number', 'header': 'Scheduling Horizon', 'master_mapper_id': 2},
                {'display_name': 'FOL Horizon', 'col_code': 'fh', 'table_field': 'fol_horizon', 'col_position': 7, 'visible': True, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'number', 'header': 'FOL Horizon', 'master_mapper_id': 2},
                {'display_name': 'Residual Buffer', 'col_code': 'rb', 'table_field': 'residual_buffer', 'col_position': 8, 'visible': True, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'number', 'header': 'Residual Buffer', 'master_mapper_id': 2},
                {'display_name': 'Plant', 'col_code': 'pl', 'table_field': 'plant', 'col_position': 9, 'visible': True, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'number', 'header': 'Plant', 'master_mapper_id': 2},
                {'display_name': 'Department', 'col_code': 'dp', 'table_field': 'dept', 'col_position': 10, 'visible': True, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'number', 'header': 'Department', 'master_mapper_id': 2},
                {'display_name': 'Cumulative WIP Limit', 'col_code': 'cwl', 'table_field': 'cumulative_wip_limit', 'col_position': 11, 'visible': True, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'number', 'header': 'Cumulative WIP Limit', 'master_mapper_id': 2},
                {'display_name': 'Attribute 1', 'col_code': 'a1', 'table_field': 'ccr_attr1', 'col_position': 12, 'visible': True, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'string', 'header': 'Attribute 1', 'master_mapper_id': 2},
                {'display_name': 'Attribute 2', 'col_code': 'a2', 'table_field': 'ccr_attr2', 'col_position': 13, 'visible': True, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'string', 'header': 'Attribute 2', 'master_mapper_id': 2},
                {'display_name': 'Attribute 3', 'col_code': 'a3', 'table_field': 'ccr_attr3', 'col_position': 14, 'visible': True, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'string', 'header': 'Attribute 3', 'master_mapper_id': 2},
                {'display_name': 'Attribute 4', 'col_code': 'a4', 'table_field': 'ccr_attr4', 'col_position': 15, 'visible': True, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'string', 'header': 'Attribute 4', 'master_mapper_id': 2},
                {'display_name': 'Attribute 5', 'col_code': 'a5', 'table_field': 'ccr_attr5', 'col_position': 16, 'visible': True, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'string', 'header': 'Attribute 5', 'master_mapper_id': 2},
                {'display_name': 'Attribute 6', 'col_code': 'a6', 'table_field': 'ccr_attr6', 'col_position': 17, 'visible': True, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'string', 'header': 'Attribute 6', 'master_mapper_id': 2},
                {'display_name': 'Attribute 7', 'col_code': 'a7', 'table_field': 'ccr_attr7', 'col_position': 18, 'visible': True, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'string', 'header': 'Attribute 7', 'master_mapper_id': 2},
                {'display_name': 'Attribute 8', 'col_code': 'a8', 'table_field': 'ccr_attr8', 'col_position': 19, 'visible': True, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'string', 'header': 'Attribute 8', 'master_mapper_id': 2},
                {'display_name': 'Attribute 9', 'col_code': 'a9', 'table_field': 'ccr_attr9', 'col_position': 20, 'visible': True, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'string', 'header': 'Attribute 9', 'master_mapper_id': 2},
                {'display_name': 'Attribute 10', 'col_code': 'a10', 'table_field': 'ccr_attr10', 'col_position': 21, 'visible': True, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'string', 'header': 'Attribute 10', 'master_mapper_id': 2},
                {'display_name': 'CCR Group', 'col_code': 'cgid', 'table_field': 'ccr_group', 'col_position': 22, 'visible': True, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'number', 'header': 'CCR Group', 'master_mapper_id': 2},
                {'display_name': 'Major Reason Id', 'col_code': 'majId', 'table_field': 'major_reason_id', 'col_position': 1, 'visible': False, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'number', 'header': 'Major Reason Id', 'master_mapper_id': 3},
                {'display_name': 'Major Reason Code', 'col_code': 'majcd', 'table_field': 'major_reason_code', 'col_position': 2, 'visible': False, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'string', 'header': 'Major Reason Code', 'master_mapper_id': 3},
                {'display_name': 'Major Reason Description', 'col_code': 'majdsc', 'table_field': 'major_reason_desc', 'col_position': 3, 'visible': True, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'string', 'header': 'Major Reason Description', 'master_mapper_id': 3},
                {'display_name': 'Minor Reason Id', 'col_code': 'minId', 'table_field': 'minor_reason_id', 'col_position': 4, 'visible': False, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'number', 'header': 'Minor Reason Id', 'master_mapper_id': 3},
                {'display_name': 'Minor Reason Code', 'col_code': 'mincd', 'table_field': 'minor_reason_code', 'col_position': 5, 'visible': False, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'string', 'header': 'Minor Reason Code', 'master_mapper_id': 3},
                {'display_name': 'Minor Reason Description', 'col_code': 'mindsc', 'table_field': 'minor_reason_desc', 'col_position': 6, 'visible': True, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'string', 'header': 'Minor Reason Description', 'master_mapper_id': 3},
                {'display_name': 'Plant', 'col_code': 'pl', 'table_field': 'plant_id', 'col_position': 7, 'visible': False, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'number', 'header': 'Plant', 'master_mapper_id': 3},
                {'display_name': 'Plant Name', 'col_code': 'plnm', 'table_field': 'plant_name', 'col_position': 8, 'visible': True, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'string', 'header': 'Plant Name', 'master_mapper_id': 3},
                {'display_name': 'Holiday Id', 'col_code': 'hid', 'table_field': 'id', 'col_position': 1, 'visible': False, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'number', 'header': 'Holiday Id', 'master_mapper_id': 4},
                {'display_name': 'Day Of Week', 'col_code': 'dow', 'table_field': 'day_of_week', 'col_position': 2, 'visible': True, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'string', 'header': 'Day Of Week', 'master_mapper_id': 4},
                {'display_name': 'Start Date', 'col_code': 'sd', 'table_field': 'holiday_start_date', 'col_position': 3, 'visible': True, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'string', 'header': 'Start Date', 'master_mapper_id': 4},
                {'display_name': 'End Date', 'col_code': 'ed', 'table_field': 'holiday_end_date', 'col_position': 4, 'visible': True, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'string', 'header': 'End Date', 'master_mapper_id': 4},
                {'display_name': 'Is Working Day', 'col_code': 'iwd', 'table_field': 'is_working_day', 'col_position': 5, 'visible': True, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'number', 'header': 'Is Working Day', 'master_mapper_id': 4},
                {'display_name': 'Description', 'col_code': 'dsc', 'table_field': 'description', 'col_position': 6, 'visible': True, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'string', 'header': 'Description', 'master_mapper_id': 4},
                {'display_name': 'CCR', 'col_code': 'ccr_id', 'table_field': 'ccr', 'col_position': 7, 'visible': True, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'number', 'header': 'CCR', 'master_mapper_id': 4},
                {'display_name': 'Plant', 'col_code': 'plid', 'table_field': 'plant', 'col_position': 8, 'visible': True, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'number', 'header': 'Plant', 'master_mapper_id': 4},
                {'display_name': 'Plant Name', 'col_code': 'plnm', 'table_field': 'plant__plant_name', 'col_position': 9, 'visible': True, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'string', 'header': 'Plant Name', 'master_mapper_id': 4},
                {'display_name': 'Repeatation Bucket', 'col_code': 'rb', 'table_field': 'repeatation_bucket', 'col_position': 10, 'visible': True, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'string', 'header': 'Repeatation Bucket', 'master_mapper_id': 4},
                {'display_name': 'Repeat Duration in Weeks', 'col_code': 'rd', 'table_field': 'repeat_duration_in_weeks', 'col_position': 11, 'visible': True, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'number', 'header': 'Repeat Duration in Weeks', 'master_mapper_id': 4},
                {'display_name': 'Is Active', 'col_code': 'iv', 'table_field': 'is_valid', 'col_position': 23, 'visible': True, 'cell_alignment': 'center', 'is_valid': True, 'data_type': 'boolean', 'header': 'Is Active', 'master_mapper_id': 2},
            ]

            for item in data:
                # First, verify the master_mapper exists
                try:
                    master_mapper = MasterMapper.objects.get(id=item['master_mapper_id'])
                except MasterMapper.DoesNotExist:
                    self.stdout.write(self.style.WARNING(
                        f"Skipping config with col_code={item['col_code']} due to missing MasterMapper with master_id={item['master_mapper_id']}"
                    ))
                    continue

                # Use the combination of master_mapper and col_code to find the record
                try:
                    existing_config = MDMConfiguration.objects.get(
                        master_mapper=item['master_mapper_id'],
                        table_field=item['table_field']
                    )
                    
                    # Compare existing values with new values to check if an update is needed
                    needs_update = False
                    changes = []
                    
                    # Define the fields to compare
                    fields_to_check = {
                        'display_name': item.get('display_name', ''),
                        'col_position': item.get('col_position', 0),
                        'visible': item.get('visible', True),
                        'cell_alignment': item.get('cell_alignment', ''),
                        'is_valid': item.get('is_valid', True),
                        'data_type': item.get('data_type', ''),
                        'header': item.get('header', ''),
                    }

                    # Check if master_mapper needs to be updated
                    if existing_config.master_mapper.id != master_mapper.id:
                        needs_update = True
                        changes.append(f"master_mapper: '{existing_config.master_mapper.id}' → '{master_mapper.id}'")
                        existing_config.master_mapper = master_mapper
                        
                    # Check each field for changes
                    for field, new_value in fields_to_check.items():
                        current_value = getattr(existing_config, field)
                        
                        # Normalize strings by stripping whitespace before comparison
                        if isinstance(current_value, str) and isinstance(new_value, str):
                            if current_value.strip() != new_value.strip():
                                needs_update = True
                                changes.append(f"{field}: '{current_value}' → '{new_value}'")
                                setattr(existing_config, field, new_value.strip())
                        # For all other types, do a direct comparison
                        elif current_value != new_value:
                            needs_update = True
                            changes.append(f"{field}: '{current_value}' → '{new_value}'")
                            setattr(existing_config, field, new_value)
                    
                    if needs_update:
                        existing_config.save()
                        updated_count += 1
                        logger.info(f"  Updated MDMConfiguration: {existing_config.display_name} (ID: {existing_config.id})")
                        for change in changes:
                            self.stdout.write(f'    - {change}')
                    else:
                        skipped_count += 1
                        logger.info(f'  Skipped MDMConfiguration: {existing_config.display_name} (ID: {existing_config.id}) - no changes needed')
                        
                except MDMConfiguration.DoesNotExist:
                    # Create a new record as it doesn't exist.
                    new_config = MDMConfiguration.objects.create(
                        master_mapper=master_mapper,
                        col_code=item['col_code'],
                        display_name=item['display_name'],
                        table_field=item['table_field'],
                        col_position=item['col_position'],
                        visible=item['visible'],
                        cell_alignment=item['cell_alignment'],
                        is_valid=item['is_valid'],
                        data_type=item['data_type'],
                        header=item['header'],
                    )
                    
                    created_count += 1
                    logger.info(f"  Created MDMConfiguration: {new_config.display_name} (ID: {new_config.id})")
            
            # Show summary statistics
            if skipped_count > 0:
                logger.info(f"{skipped_count} records skipped as they were already up-to-date.")

            self.stdout.write(
                self.style.SUCCESS(
                    f'MDMConfiguration: {created_count} created, {updated_count} updated, {skipped_count} skipped.'
                )
            )     
            
    def seed_task_action_status_master(self):
        """Seed the TaskActionStatusMaster table - only update when values actually change"""
        logger.info("Seeding TaskActionStatusMaster...")

        created_count = 0
        updated_count = 0
        skipped_count = 0

        data = [
            {'task_status_id': 1, 'task_status_desc': 'Pending'},
            {'task_status_id': 2, 'task_status_desc': 'Partially Approved'},
            {'task_status_id': 3, 'task_status_desc': 'Approved'},
            {'task_status_id': 4, 'task_status_desc': 'Rejected'},
        ]

        for item in data:
            try:
                existing_status = TaskActionStatusMaster.objects.get(task_status_id=item['task_status_id'])

                # Check for updates
                current_desc = (existing_status.task_status_desc or '').strip()
                new_desc = (item['task_status_desc'] or '').strip()

                if current_desc != new_desc:
                    existing_status.task_status_desc = new_desc
                    existing_status.save()
                    updated_count += 1
                    logger.info(f'  Updated TaskActionStatusMaster: ID {item["task_status_id"]}')
                    logger.info(f'    - task_status_desc: "{current_desc}" → "{new_desc}"')
                else:
                    skipped_count += 1
                    logger.info(f'  Skipped TaskActionStatusMaster: ID {item["task_status_id"]} - no changes needed')

            except TaskActionStatusMaster.DoesNotExist:
                # Create only if not exists
                TaskActionStatusMaster.objects.create(
                    task_status_id=item['task_status_id'],
                    task_status_desc=item['task_status_desc']
                )
                created_count += 1
                logger.info(f'  Created TaskActionStatusMaster: ID {item["task_status_id"]}, Desc "{item["task_status_desc"]}"')

        # Summary
        self.stdout.write(
            self.style.SUCCESS(
                f'TaskActionStatusMaster: {created_count} created, {updated_count} updated, {skipped_count} skipped (no changes)'
            )
        )

    def seed_task_action_type_master(self):
        """Seed the TaskActionTypeMaster table - only update when values actually change"""
        logger.info("Seeding TaskActionTypeMaster...")

        created_count = 0
        updated_count = 0
        skipped_count = 0

        data = [
            {'action_type_id': 1, 'action_type_desc': 'Add'},
            {'action_type_id': 2, 'action_type_desc': 'Modify'},
            {'action_type_id': 3, 'action_type_desc': 'Delete'},
        ]

        for item in data:
            try:
                existing_type = TaskActionTypeMaster.objects.get(action_type_id=item['action_type_id'])

                # Normalize and compare descriptions
                current_desc = (existing_type.action_type_desc or '').strip()
                new_desc = (item['action_type_desc'] or '').strip()

                if current_desc != new_desc:
                    existing_type.action_type_desc = new_desc
                    existing_type.save()
                    updated_count += 1
                    logger.info(f'  Updated TaskActionTypeMaster: ID {item["action_type_id"]}')
                    logger.info(f'    - action_type_desc: "{current_desc}" → "{new_desc}"')
                else:
                    skipped_count += 1
                    logger.info(f'  Skipped TaskActionTypeMaster: ID {item["action_type_id"]} - no changes needed')

            except TaskActionTypeMaster.DoesNotExist:
                TaskActionTypeMaster.objects.create(
                    action_type_id=item['action_type_id'],
                    action_type_desc=item['action_type_desc']
                )
                created_count += 1
                logger.info(f'  Created TaskActionTypeMaster: ID {item["action_type_id"]}, Desc "{item["action_type_desc"]}"')

        self.stdout.write(
            self.style.SUCCESS(
                f'TaskActionTypeMaster: {created_count} created, {updated_count} updated, {skipped_count} skipped (no changes)'
            )
        )

    def seed_close_type_master(self):
        """Seed the CloseTypeMaster table - only update when values actually change"""
        logger.info("Seeding CloseTypeMaster...")

        data = [
            {"close_type": "Short Close", "close_type_code": "0", "is_valid": True},
            {"close_type": "Complete Close", "close_type_code": "1", "is_valid": True},
        ]

        created_count = 0
        updated_count = 0
        skipped_count = 0

        for item in data:
            try:
                existing = CloseTypeMaster.objects.get(close_type=item["close_type"])

                changes = {}
                if (existing.close_type_code or '') != item["close_type_code"]:
                    changes["close_type_code"] = item["close_type_code"]
                if existing.is_valid != item["is_valid"]:
                    changes["is_valid"] = item["is_valid"]

                if changes:
                    for field, new_val in changes.items():
                        old_val = getattr(existing, field)
                        self.stdout.write(
                            f'  - {field}: "{old_val}" → "{new_val}"'
                        )
                        setattr(existing, field, new_val)
                    existing.save()
                    updated_count += 1
                    logger.info(f'  Updated CloseTypeMaster: {item["close_type"]}')
                else:
                    skipped_count += 1
                    logger.info(f'  Skipped CloseTypeMaster: {item["close_type"]} - no changes needed')

            except CloseTypeMaster.DoesNotExist:
                CloseTypeMaster.objects.create(
                    close_type=item["close_type"],
                    close_type_code=item["close_type_code"],
                    is_valid=item["is_valid"]
                )
                created_count += 1
                logger.info(f'  Created CloseTypeMaster: {item["close_type"]}')

        self.stdout.write(
            self.style.SUCCESS(
                f'CloseTypeMaster: {created_count} created, {updated_count} updated, {skipped_count} skipped (no changes)'
            )
        )
