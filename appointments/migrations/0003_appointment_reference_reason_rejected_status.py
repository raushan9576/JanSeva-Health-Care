import appointments.models
from django.db import migrations, models


def populate_booking_references(apps, schema_editor):
    Appointment = apps.get_model("appointments", "Appointment")
    database = schema_editor.connection.alias
    appointments = Appointment.objects.using(database).filter(reference="")
    for appointment in appointments.iterator():
        appointment.reference = appointments.models.generate_booking_reference()
        appointment.save(update_fields=["reference"], using=database)


class Migration(migrations.Migration):

    dependencies = [
        ("appointments", "0002_remove_appointment_patient_note"),
    ]

    operations = [
        migrations.AddField(
            model_name="appointment",
            name="reference",
            field=models.CharField(
                default="",
                editable=False,
                max_length=37,
            ),
        ),
        migrations.RunPython(
            populate_booking_references,
            migrations.RunPython.noop,
        ),
        migrations.AlterField(
            model_name="appointment",
            name="reference",
            field=models.CharField(
                default=appointments.models.generate_booking_reference,
                editable=False,
                max_length=37,
                unique=True,
            ),
        ),
        migrations.AddField(
            model_name="appointment",
            name="reason",
            field=models.CharField(blank=True, max_length=500),
        ),
        migrations.AlterField(
            model_name="appointment",
            name="status",
            field=models.CharField(
                choices=[
                    ("pending", "Pending confirmation"),
                    ("confirmed", "Confirmed"),
                    ("rejected", "Rejected"),
                    ("completed", "Completed"),
                    ("cancelled", "Cancelled"),
                    ("no_show", "No show"),
                ],
                db_index=True,
                default="pending",
                max_length=12,
            ),
        ),
    ]
