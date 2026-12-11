from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("medias", "0007_media_checksum_algorithm_media_content_hash_and_more"),
    ]

    operations = [
        migrations.AlterField(
            model_name="media",
            name="url",
            field=models.URLField(max_length=500),
        ),
    ]
