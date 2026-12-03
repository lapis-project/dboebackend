from django.core.management.base import BaseCommand

from belege.models import Beleg, DboeXmlFile


class Command(BaseCommand):
    help = "deletes Belege objects, file by file"

    def add_arguments(self, parser):
        parser.add_argument(
            "--starts_with",
            type=str,
            default=None,
            help="only delete Belege of files whose dboe_id starts with this value",
        )

    def handle(self, *args, **options):
        starts_with = options.get("starts_with")
        if not starts_with:
            self.stderr.write(
                self.style.WARNING(
                    "The --starts_with parameter is required; no Belege were deleted."
                )
            )
            return

        files = DboeXmlFile.objects.all().order_by("dboe_id")
        files = files.filter(dboe_id__startswith=starts_with)
        total_files = files.count()
        print(f"deleting belege from {total_files} files")
        for xml_file in files:
            belege = Beleg.objects.filter(xml_file=xml_file)
            belege.delete()
            print(f"deleted {belege.count()} entries")
            xml_file.belege_imported = False
            xml_file.save()
        print("done")
