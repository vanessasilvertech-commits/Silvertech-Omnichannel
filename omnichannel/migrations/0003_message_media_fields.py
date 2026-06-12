"""
Migration #0003 — Campos de mídia na Message (Card #035).

Adiciona:
- message_type  (text | image | document | audio)
- media_url     (URL de download da mídia na Meta)
- media_mime_type
- media_id      (ID do objeto de mídia na Meta)

body passa a aceitar blank=True para mensagens de mídia sem legenda.
"""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('omnichannel', '0002_message_external_id'),
    ]

    operations = [
        # 1. message_type
        migrations.AddField(
            model_name='message',
            name='message_type',
            field=models.CharField(
                choices=[
                    ('text', 'Texto'),
                    ('image', 'Imagem'),
                    ('document', 'Documento'),
                    ('audio', 'Áudio'),
                ],
                default='text',
                db_index=True,
                max_length=16,
                help_text='Tipo da mensagem recebida ou enviada.',
            ),
        ),
        # 2. media_url
        migrations.AddField(
            model_name='message',
            name='media_url',
            field=models.URLField(
                blank=True,
                null=True,
                max_length=1024,
                help_text='URL de download da mídia na API da Meta (imagem, documento ou áudio).',
            ),
        ),
        # 3. media_mime_type
        migrations.AddField(
            model_name='message',
            name='media_mime_type',
            field=models.CharField(
                blank=True,
                null=True,
                max_length=128,
                help_text='MIME type da mídia (ex.: image/jpeg, application/pdf, audio/ogg).',
            ),
        ),
        # 4. media_id
        migrations.AddField(
            model_name='message',
            name='media_id',
            field=models.CharField(
                blank=True,
                null=True,
                max_length=255,
                help_text='ID do objeto de mídia na Meta (para download posterior se necessário).',
            ),
        ),
        # 5. body passa a aceitar blank (mídia sem legenda)
        migrations.AlterField(
            model_name='message',
            name='body',
            field=models.TextField(
                blank=True,
                default='',
                help_text='Texto da mensagem. Vazio para mensagens de mídia sem legenda.',
            ),
        ),
    ]
