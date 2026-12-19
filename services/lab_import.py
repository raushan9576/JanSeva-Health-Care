from collections import defaultdict
from decimal import Decimal, InvalidOperation
from zipfile import BadZipFile

from django.core.exceptions import ValidationError
from django.db import DataError, IntegrityError, transaction

from .models import LabDepartment, LabPackage, LabTest


REQUIRED_HEADERS = {
    "packageid",
    "packagename",
    "deptname",
    "TestCode",
    "TestName",
}


class ImportSummary:
    def __init__(self):
        self.imported = 0
        self.updated = 0
        self.skipped = 0
        self.failed = 0
        self.tests = {"imported": 0, "updated": 0, "skipped": 0, "failed": 0}
        self.packages = {"imported": 0, "updated": 0, "skipped": 0, "failed": 0}
        self.source_rows = 0
        self.errors = []

    def record(self, kind, outcome, count=1):
        setattr(self, outcome, getattr(self, outcome) + count)
        self.tests[outcome] += count if kind == "test" else 0
        self.packages[outcome] += count if kind == "package" else 0

    def add_error(self, message):
        if len(self.errors) < 100:
            self.errors.append(message)

    def as_dict(self):
        return {
            "source_rows": self.source_rows,
            "imported": self.imported,
            "updated": self.updated,
            "skipped": self.skipped,
            "failed": self.failed,
            "tests": self.tests,
            "packages": self.packages,
            "errors": self.errors,
        }


def _text(value):
    if value is None:
        return ""
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def _decimal(value):
    value = _text(value).strip()
    if not value:
        return None
    try:
        return Decimal(value)
    except InvalidOperation as error:
        raise ValueError(f"Invalid source price: {value}") from error


def _row_dict(headers, values):
    return {
        header: _text(values[index]) if index < len(values) else ""
        for index, header in enumerate(headers)
    }


def _canonical_test_row(rows):
    return next(
        (
            row
            for row in rows
            if row.get("packageid", "").strip() in {"", "0"}
        ),
        rows[0],
    )


def _test_values(stable_code, rows, department):
    source = _canonical_test_row(rows)
    return {
        "stable_code": stable_code,
        "source_code": source["TestCode"],
        "name": source["TestName"],
        "department": department,
        "source_rate": _decimal(source.get("Rate")),
        "source_rate1": _decimal(source.get("Rate1")),
        "sample_type": source.get("SampleTypeName", ""),
        "container": source.get("Container", ""),
        "color": source.get("ColorName", ""),
        "method": source.get("method", ""),
        "report_delivery_days": source.get("ReportDeliverydays", ""),
        "processing_days": source.get("Processingdays", ""),
        "source_centre": source.get("centre", ""),
        "test_centre": source.get("Testcentre", ""),
        "outsourced_lab": source.get("OutSourceLab", ""),
        "in_out_house": source.get("In_Out_House", ""),
        "sample_remarks": source.get("SampleRemarks", ""),
        "test_category": source.get("TestCategory", ""),
        "source_rows": rows,
        "is_independently_bookable": any(
            row.get("packageid", "").strip() in {"", "0"} for row in rows
        ),
    }


def _package_values(package_id, row):
    return {
        "source_package_id": package_id,
        "source_code": row.get("TestCode", ""),
        "name": row["packagename"],
        "source_rate": _decimal(row.get("Rate")),
        "source_rate1": _decimal(row.get("Rate1")),
        "source_rows": [row],
    }


def _upsert_catalogue_item(model, lookup, values, reset_verification):
    instance = model.objects.filter(**lookup).first()
    if instance is None:
        instance = model(**values)
        instance.full_clean()
        instance.save()
        return instance, "imported"

    changed = any(
        getattr(instance, field) != value
        for field, value in values.items()
        if field not in {"department"}
    ) or (
        "department" in values
        and instance.department_id != values["department"].pk
    )
    if not changed:
        return instance, "skipped"

    for field, value in values.items():
        setattr(instance, field, value)
    if reset_verification:
        instance.is_verified = False
        instance.is_available = False
        instance.price = None
    instance.full_clean()
    instance.save()
    return instance, "updated"


def import_lab_workbook(source):
    summary = ImportSummary()
    try:
        from openpyxl import load_workbook
        from openpyxl.utils.exceptions import InvalidFileException
    except ImportError as error:
        raise ValueError(
            "Excel imports require openpyxl. Install project dependencies with "
            "'python -m pip install -r requirements.txt'."
        ) from error

    try:
        workbook = load_workbook(source, read_only=True, data_only=True)
    except (BadZipFile, InvalidFileException) as error:
        raise ValueError("Could not read the .xlsx workbook.") from error
    try:
        if not workbook.sheetnames:
            raise ValueError("Workbook does not contain a worksheet.")
        worksheet = workbook[workbook.sheetnames[0]]
        rows = worksheet.iter_rows(values_only=True)
        headers = [_text(value).strip() for value in next(rows, ())]
        missing_headers = REQUIRED_HEADERS.difference(headers)
        if missing_headers:
            raise ValueError(
                "Workbook is missing required columns: "
                + ", ".join(sorted(missing_headers))
            )

        tests_by_code = defaultdict(list)
        packages_by_id = {}
        for values in rows:
            row = _row_dict(headers, values)
            if not any(value.strip() for value in row.values()):
                continue
            summary.source_rows += 1
            if row.get("deptname", "").strip().upper() == "PACKAGE":
                package_id = row.get("packageid", "").strip()
                if not package_id or package_id == "0" or not row.get(
                    "packagename", ""
                ).strip():
                    summary.record("package", "failed")
                    summary.add_error(
                        f"Row {summary.source_rows + 1}: package id or name is missing."
                    )
                    continue
                if package_id in packages_by_id:
                    summary.record("package", "failed")
                    summary.add_error(
                        f"Row {summary.source_rows + 1}: duplicate package id "
                        f"{package_id}."
                    )
                    continue
                packages_by_id[package_id] = row
                continue

            stable_code = row.get("TestCode", "").strip().upper()
            if not stable_code or not row.get("TestName", "").strip():
                summary.record("test", "failed")
                summary.add_error(
                    f"Row {summary.source_rows + 1}: test code or name is missing."
                )
                continue
            tests_by_code[stable_code].append(row)

        test_objects = {}
        changed_test_ids = set()
        for stable_code, source_rows in tests_by_code.items():
            names = {row["TestName"] for row in source_rows}
            if len(names) != 1:
                summary.record("test", "failed")
                summary.add_error(
                    f"Test code {stable_code} has conflicting source names."
                )
                continue
            canonical = _canonical_test_row(source_rows)
            department_name = canonical.get("deptname", "").strip()
            try:
                with transaction.atomic():
                    department = None
                    if department_name:
                        department, _ = LabDepartment.objects.get_or_create(
                            name=department_name
                        )
                    test, outcome = _upsert_catalogue_item(
                        LabTest,
                        {"stable_code": stable_code},
                        _test_values(stable_code, source_rows, department),
                        reset_verification=True,
                    )
                test_objects[stable_code] = test
                summary.record("test", outcome)
                if outcome in {"imported", "updated"}:
                    changed_test_ids.add(test.pk)
            except (DataError, IntegrityError, ValidationError, ValueError) as error:
                summary.record("test", "failed")
                summary.add_error(f"Test code {stable_code}: {error}")

        package_objects = {}
        package_outcomes = {}
        for package_id, source_row in packages_by_id.items():
            try:
                with transaction.atomic():
                    package, outcome = _upsert_catalogue_item(
                        LabPackage,
                        {"source_package_id": package_id},
                        _package_values(package_id, source_row),
                        reset_verification=True,
                    )
                package_objects[package_id] = package
                package_outcomes[package_id] = outcome
                summary.record("package", outcome)
            except (DataError, IntegrityError, ValidationError, ValueError) as error:
                summary.record("package", "failed")
                summary.add_error(f"Package {package_id}: {error}")

        for package_id, package in package_objects.items():
            source_codes = sorted(
                code
                for code, source_rows in tests_by_code.items()
                if code in test_objects
                and any(row.get("packageid", "").strip() == package_id for row in source_rows)
            )
            members = {test_objects[code] for code in source_codes}
            current_members = set(package.tests.all())
            previous_source_codes = set(package.source_test_codes)
            manual_members = {
                test
                for test in current_members
                if test.stable_code not in previous_source_codes
            }
            desired_members = manual_members | members
            membership_changed = (
                desired_members != current_members
                or set(source_codes) != previous_source_codes
            )
            member_source_changed = any(
                test.pk in changed_test_ids for test in members
            )
            if membership_changed or member_source_changed:
                package.tests.set(desired_members)
                package.source_test_codes = source_codes
                package.is_verified = False
                package.is_available = False
                package.price = None
                package.save(
                    update_fields=[
                        "source_test_codes",
                        "is_verified",
                        "is_available",
                        "price",
                        "updated_at",
                    ]
                )
                if package_outcomes[package_id] == "skipped":
                    summary.skipped -= 1
                    summary.packages["skipped"] -= 1
                    summary.record("package", "updated")

        return summary
    finally:
        workbook.close()
