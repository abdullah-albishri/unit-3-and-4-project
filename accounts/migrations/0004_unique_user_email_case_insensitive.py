from django.db import migrations, models
from django.db.models import Q
from django.db.models.functions import Lower


INDEX_NAME = "auth_user_email_ci_uniq"


def add_email_constraint(apps, schema_editor):
    if not schema_editor.connection.features.supports_partial_indexes:
        return
    user_model = apps.get_model("auth", "User")
    constraint = models.UniqueConstraint(
        Lower("email"),
        condition=~Q(email=""),
        name=INDEX_NAME,
    )
    schema_editor.add_constraint(user_model, constraint)


def remove_email_constraint(apps, schema_editor):
    if not schema_editor.connection.features.supports_partial_indexes:
        return
    user_model = apps.get_model("auth", "User")
    constraint = models.UniqueConstraint(
        Lower("email"),
        condition=~Q(email=""),
        name=INDEX_NAME,
    )
    schema_editor.remove_constraint(user_model, constraint)


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0003_alter_plan_max_employees"),
        ("auth", "0012_alter_user_first_name_max_length"),
    ]

    operations = [
        migrations.RunPython(add_email_constraint, remove_email_constraint),
    ]
