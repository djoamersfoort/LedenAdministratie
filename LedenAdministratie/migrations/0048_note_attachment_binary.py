from django.db import migrations, models


def clear_legacy_attachment_paths(apps, schema_editor):
    note_model = apps.get_model("LedenAdministratie", "Note")
    note_model.objects.using(schema_editor.connection.alias).update(attachment=None)


class Migration(migrations.Migration):

    dependencies = [
        ("LedenAdministratie", "0047_note_attachment_randomized_upload"),
    ]

    operations = [
        migrations.RunPython(
            clear_legacy_attachment_paths,
            migrations.RunPython.noop,
        ),
        migrations.RemoveField(
            model_name="note",
            name="attachment",
        ),
        migrations.AddField(
            model_name="note",
            name="attachment",
            field=models.BinaryField(blank=True, null=True, editable=True),
        ),
        migrations.AddField(
            model_name="note",
            name="attachment_name",
            field=models.CharField(blank=True, default="", max_length=255),
        ),
    ]
