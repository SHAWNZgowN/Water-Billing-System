import re

from django.db import migrations, models


def _backfill_route_code(apps, schema_editor):
    Route = apps.get_model("billing", "Route")
    for route in Route.objects.all().order_by("pk"):
        if getattr(route, "code", None):
            continue
        base = re.sub(r"[^A-Z0-9]+", "-", (route.name or "").upper()).strip("-")[:20]
        if not base:
            base = f"R-{route.pk:03d}"
        candidate = base[:20]
        suffix = 2
        while Route.objects.filter(code=candidate).exclude(pk=route.pk).exists():
            tail = f"-{suffix}"
            candidate = f"{base[: 20 - len(tail)]}{tail}"
            suffix += 1
        route.code = candidate
        route.save(update_fields=["code"])


class Migration(migrations.Migration):
    dependencies = [
        ("billing", "0008_route_stop_assignment"),
    ]

    operations = [
        migrations.AddField(
            model_name="route",
            name="code",
            field=models.CharField(
                max_length=20,
                null=True,
                blank=True,
                help_text="Stable short route code, e.g. R-001.",
            ),
        ),
        migrations.RunPython(_backfill_route_code, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="route",
            name="code",
            field=models.CharField(
                max_length=20,
                unique=True,
                help_text="Stable short route code, e.g. R-001.",
            ),
        ),
    ]
