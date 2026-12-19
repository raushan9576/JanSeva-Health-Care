from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from services.lab_import import import_lab_workbook


class Command(BaseCommand):
    help = "Import or update laboratory tests and packages from an .xlsx workbook."

    def add_arguments(self, parser):
        parser.add_argument(
            "--file",
            required=True,
            help="Path to the source .xlsx workbook.",
        )

    def handle(self, *args, **options):
        path = Path(options["file"])
        if not path.is_file():
            raise CommandError(f"Workbook not found: {path}")
        if path.suffix.lower() != ".xlsx":
            raise CommandError("The source workbook must use the .xlsx format.")

        try:
            with path.open("rb") as workbook:
                summary = import_lab_workbook(workbook)
        except ValueError as error:
            raise CommandError(f"Could not import workbook: {error}") from error

        self.stdout.write(f"Source rows read: {summary.source_rows}")
        self.stdout.write(
            "Imported: {imported}; updated: {updated}; skipped: {skipped}; "
            "failed: {failed}".format(**summary.as_dict())
        )
        self.stdout.write(
            "Tests: {imported} imported, {updated} updated, {skipped} skipped, "
            "{failed} failed.".format(**summary.tests)
        )
        self.stdout.write(
            "Packages: {imported} imported, {updated} updated, {skipped} skipped, "
            "{failed} failed.".format(**summary.packages)
        )
        for error in summary.errors:
            self.stderr.write(error)
        if summary.failed:
            raise CommandError(
                f"{summary.failed} catalogue record(s) failed to import."
            )
