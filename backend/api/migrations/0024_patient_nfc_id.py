from django.db import migrations, models


def assign_sequential_nfc_ids(apps, schema_editor):
    Patient = apps.get_model("api", "Patient")
    patients = list(Patient.objects.order_by("created_at", "id"))
    for idx, patient in enumerate(patients, start=1):
        patient.nfc_id = f"pt-{idx:04d}"
        patient.save(update_fields=["nfc_id"])


class Migration(migrations.Migration):

    dependencies = [
        ("api", "0023_insurer_demo_review"),
    ]

    operations = [
        migrations.AddField(
            model_name="patient",
            name="nfc_id",
            field=models.CharField(blank=True, db_index=True, max_length=20, null=True),
        ),
        migrations.RunPython(assign_sequential_nfc_ids, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="patient",
            name="nfc_id",
            field=models.CharField(
                blank=True,
                db_index=True,
                editable=False,
                help_text="Human-readable sequential patient NFC ID (e.g. pt-0001).",
                max_length=20,
                unique=True,
            ),
        ),
    ]
