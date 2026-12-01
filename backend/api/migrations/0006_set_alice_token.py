from django.db import migrations

def set_alice_token(apps, schema_editor):
    Patient = apps.get_model('api', 'Patient')
    # Update Alice's tag token to the canonical physical token
    Patient.objects.filter(user__username='patient_alice').update(tag_token='anWsFn0II6K6Xrnpko6baw')

def reverse_token(apps, schema_editor):
    pass

class Migration(migrations.Migration):
    dependencies = [
        ('api', '0005_accesslog_break_glass_reason_and_more'),
    ]

    operations = [
        migrations.RunPython(set_alice_token, reverse_token),
    ]
