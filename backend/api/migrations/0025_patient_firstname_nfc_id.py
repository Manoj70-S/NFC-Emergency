import re
from django.db import migrations


def _nfc_prefix(first_name: str = "", username: str = "") -> str:
    letters = re.sub(r"[^A-Za-z]", "", first_name or "")
    if len(letters) < 3:
        letters += re.sub(r"[^A-Za-z]", "", username or "")
    return (letters[:3] or "PAT").upper().ljust(3, "X")


def update_to_firstname_nfc_ids(apps, schema_editor):
    Patient = apps.get_model("api", "Patient")
    patients = list(Patient.objects.select_related("user").order_by("created_at", "id"))
    for idx, patient in enumerate(patients, start=1):
        first_name = patient.user.first_name if patient.user_id else ""
        username = patient.user.username if patient.user_id else ""
        patient.nfc_id = f"{_nfc_prefix(first_name, username)}-{idx:04d}"
        patient.save(update_fields=["nfc_id"])


class Migration(migrations.Migration):

    dependencies = [
        ("api", "0024_patient_nfc_id"),
    ]

    operations = [
        migrations.RunPython(update_to_firstname_nfc_ids, migrations.RunPython.noop),
    ]
