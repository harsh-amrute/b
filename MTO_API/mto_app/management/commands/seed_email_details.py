from cgitb import lookup
import logging
from django.core.management.base import BaseCommand
from django.db import transaction
from mto_app.models import EmailDetails

logger = logging.getLogger(__name__)

class Command(BaseCommand):
    help = 'Seeds Email Details tables with full sync detection.'#

    def handle(self, *args, **kwargs):
        try:
            with transaction.atomic():
                logger.info(
                    self.style.SUCCESS('Starting Email Details seeding...')
                )

                if self.check_seeding_status():
                    return

                self.stdout.write(self.style.SUCCESS("Starting seeding process..."))

                self.seed_email_details()

                self.stdout.write(self.style.SUCCESS("Seeding process for Emails Details completed."))

        except Exception as e:
            self.stdout.write(self.style.ERROR(f"Seeding failed. Rolled back all changes. Error: {str(e)}"))

    def check_seeding_status(self):
        """Check if seeding has already been performed"""
        # Count existing entries
        total = sum([
            EmailDetails.objects.count()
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

    def seed_email_details(self):
        """Seed the Email Details table - only update when values actually change"""
        logger.info("Seeding Email Details...")

        data = [
            {
                "email_from": None,
                "password": None,
                "email_to": None,
                "cc": None,
                "email_type": "Run Finish Alert",
                "subject": "Daily Run Finish Alert",
                "template": "EngineRunStatus.html"
            },
            {
                "email_from": None,
                "password": None,
                "email_to": None,
                "cc": None,
                "email_type": "Daily Data Unavailability Alert",
                "subject": "Daily Data Unavailability Alert",
                "template": "DailyDataUnavailabilityAlert.html"
            },
            {
                "email_from": None,
                "password": None,
                "email_to": None,
                "cc": None,
                "email_type": "Invalid Data Alert",
                "subject": "Invalid Data Alert",
                "template": "InvalidDataAlert.html"
            },
            {
                "email_from": None,
                "password": None,
                "email_to": None,
                "cc": None,
                "email_type": "Run Failure Alert",
                "subject": "Run Failure Alert",
                "template": "EngineRunStatus.html"
            }
        ]

        created_count = 0
        skipped_count = 0

        # FETCH KEYS OF EXISTING RECORDS FOR EFFICIENT LOOKUPS 
        existing_types = set(EmailDetails.objects.values_list('email_type', 'template'))
        self.stdout.write(f"  Found {len(existing_types)} existing Email Details keys.")

        # PREPARE NEW RECORDS IN-MEMORY ---
        email_details_to_create = []
        for item in data:
            lookup_key = (item['email_type'], item['template'])
            if lookup_key in existing_types:
                skipped_count += 1
                continue
            # Entry does not exist, so we prepare it for creation 
            email_details_to_create.append(EmailDetails(**item))

        # PERFORM A SINGLE BULK CREATE OPERATION 
        if email_details_to_create:
            # Create all the new records in one database query.
            created_objects = EmailDetails.objects.bulk_create(email_details_to_create)
            created_count = len(created_objects)
            self.stdout.write(f"  Bulk created {created_count} new Email Details.")
        else:
            self.stdout.write("  No new Email Details to create.")

        # SHOW SUMMARY 
        self.stdout.write(
            self.style.SUCCESS(
                f'Email Details: {created_count} created, {skipped_count} skipped (no changes)'
            )
        )
