"""
Regras de negócio do omnichannel (handlers de provedores externos).
"""
from __future__ import annotations

import logging
from typing import Any, Iterator

import requests
from django.conf import settings
from django.db import transaction

from crm.models import Contact, Lead

from .models import Conversation, Message

logger = logging.getLogger(__name__)

WHATSAPP_CHANNEL = 'whatsapp'
WHATSAPP_GRAPH_API_VERSION = 'v19.0'


def _iter_meta_values(payload: dict[str, Any]) -> Iterator[dict[str, Any]]:
    """Percorre entry -> changes -> value do payload padrão da Meta."""
    for entry in payload.get('entry', []):
        if not isinstance(entry, dict):
            continue
        for change in entry.get('changes', []):
            if not isinstance(change, dict):
                continue
            value = change.get('value')
            if isinstance(value, dict):
                yield value


def _ensure_active_lead(contact: Contact) -> Lead:
    """
    Garante que o contato possui um Lead ativo (status != lost/won).

    Regra de negócio (Card #037):
    - Se já existe Lead com status diferente de 'lost' ou 'won', reutiliza sem alteração.
    - Se o Lead existente está fechado ('lost'/'won'), reabre-o com status 'new',
      pois Lead é OneToOneField e não é possível criar um segundo para o mesmo contato.
    - Se não existe nenhum Lead, cria com status 'new' e source 'whatsapp'.

    Retorna o Lead existente ou recém-criado/reaberto.
    """
    CLOSED_STATUSES = {Lead.Status.WON, Lead.Status.LOST}

    try:
        existing = contact.lead  # OneToOne — lança Lead.DoesNotExist se não existe
        if existing.status not in CLOSED_STATUSES:
            # Lead ativo — nada a fazer.
            return existing

        # Lead fechado: reabre para novo ciclo de venda.
        logger.info(
            '[lead] Lead fechado (status=%s) reaberto como novo ciclo | lead=%s | contact=%s',
            existing.status,
            existing.pk,
            contact.pk,
        )
        existing.status = Lead.Status.NEW
        existing.save(update_fields=['status', 'updated_at'])
        return existing

    except Lead.DoesNotExist:
        pass

    # Nenhum Lead existente — cria do zero.
    lead = Lead.objects.create(
        contact=contact,
        status=Lead.Status.NEW,
        source='whatsapp',
    )
    logger.info(
        '[lead] Lead criado automaticamente | lead=%s | contact=%s | workspace=%s',
        lead.pk,
        contact.pk,
        contact.workspace_id,
    )
    return lead


def _upsert_inbound_message(
    *,
    workspace_id: str,
    phone: str,
    contact_name: str,
    body: str,
    message_type: str = Message.MessageType.TEXT,
    media_url: str | None = None,
    media_mime_type: str | None = None,
    media_id: str | None = None,
) -> None:
    """Cria ou reutiliza Contact/Conversation, garante Lead ativo e persiste Message inbound."""
    with transaction.atomic():
        contact, created = Contact.objects.get_or_create(
            workspace_id=workspace_id,
            phone=phone,
            defaults={
                'name': contact_name,
                'channel_id': phone,
            },
        )
        if not created and contact.name != contact_name and contact_name != phone:
            contact.name = contact_name
            contact.save(update_fields=['name', 'updated_at'])

        # Garante Lead ativo — cria automaticamente se não existir ou se estiver fechado.
        _ensure_active_lead(contact)

        conversation = Conversation.objects.filter(
            workspace_id=workspace_id,
            contact=contact,
            channel=WHATSAPP_CHANNEL,
            status=Conversation.Status.OPEN,
        ).first()

        if conversation is None:
            conversation = Conversation.objects.create(
                workspace_id=workspace_id,
                contact=contact,
                channel=WHATSAPP_CHANNEL,
                status=Conversation.Status.OPEN,
            )

        Message.objects.create(
            conversation=conversation,
            body=body,
            message_type=message_type,
            media_url=media_url,
            media_mime_type=media_mime_type,
            media_id=media_id,
            direction=Message.Direction.INBOUND,
            status=Message.Status.DELIVERED,
        )


def _resolve_media_url(media_id: str) -> str | None:
    """
    Consulta a Graph API da Meta para obter a URL de download de um objeto de mídia.

    Retorna a URL (string) em caso de sucesso, ou None se falhar.
    O token usado é o WHATSAPP_ACCESS_TOKEN configurado no settings.
    """
    access_token = settings.WHATSAPP_ACCESS_TOKEN
    if not access_token:
        logger.warning('WHATSAPP_ACCESS_TOKEN não configurado; media_url não resolvida.')
        return None

    url = f'https://graph.facebook.com/{WHATSAPP_GRAPH_API_VERSION}/{media_id}'
    headers = {'Authorization': f'Bearer {access_token}'}

    try:
        response = requests.get(url, headers=headers, timeout=15)
        response.raise_for_status()
        data = response.json()
        return data.get('url')
    except requests.exceptions.RequestException as exc:
        logger.error(
            'Falha ao resolver media_url para media_id=%s: %s', media_id, exc, exc_info=True,
        )
        return None


def _extract_media_info(
    message: dict[str, Any],
    media_type: str,
) -> tuple[str, str | None, str | None]:
    """
    Extrai (media_id, media_mime_type, caption) de um bloco de mídia do webhook.

    Retorna uma tupla (media_id, mime_type, caption).
    """
    block = message.get(media_type, {})
    if not isinstance(block, dict):
        return '', None, None

    media_id = block.get('id', '')
    mime_type = block.get('mime_type')
    caption = block.get('caption') or ''
    return media_id, mime_type, caption


def _process_inbound_messages(value: dict[str, Any], workspace_id: str) -> None:
    """Processa blocos `messages` do webhook (texto, imagem, documento e áudio)."""
    messages = value.get('messages')
    if not messages or not isinstance(messages, list):
        return

    contacts = value.get('contacts', [])
    profile_name: str | None = None
    if contacts and isinstance(contacts[0], dict):
        profile = contacts[0].get('profile', {})\
            if isinstance(contacts[0].get('profile'), dict) else {}
        profile_name = profile.get('name')

    # Tipos de mídia suportados e seus MessageType correspondentes.
    MEDIA_TYPES: dict[str, str] = {
        'image': Message.MessageType.IMAGE,
        'document': Message.MessageType.DOCUMENT,
        'audio': Message.MessageType.AUDIO,
    }

    for message in messages:
        if not isinstance(message, dict):
            continue

        phone = message.get('from')
        if not phone:
            continue

        msg_type_raw: str = message.get('type', 'text')
        contact_name = profile_name or str(phone)

        # --- Texto ---
        if msg_type_raw == 'text':
            text_block = message.get('text', {})
            if not isinstance(text_block, dict):
                continue
            body = text_block.get('body', '')
            if not body:
                continue
            _upsert_inbound_message(
                workspace_id=workspace_id,
                phone=str(phone),
                contact_name=contact_name,
                body=body,
                message_type=Message.MessageType.TEXT,
            )

        # --- Mídia: imagem, documento, áudio ---
        elif msg_type_raw in MEDIA_TYPES:
            message_type = MEDIA_TYPES[msg_type_raw]
            media_id, mime_type, caption = _extract_media_info(message, msg_type_raw)

            if not media_id:
                logger.warning(
                    'Webhook mídia sem media_id: type=%s phone=%s', msg_type_raw, phone,
                )
                continue

            media_url = _resolve_media_url(media_id)

            _upsert_inbound_message(
                workspace_id=workspace_id,
                phone=str(phone),
                contact_name=contact_name,
                body=caption,
                message_type=message_type,
                media_url=media_url,
                media_mime_type=mime_type,
                media_id=media_id,
            )

        else:
            logger.info(
                'Tipo de mensagem WhatsApp não suportado ignorado: type=%s phone=%s',
                msg_type_raw,
                phone,
            )


def _process_message_statuses(value: dict[str, Any]) -> None:
    """Atualiza status da Message a partir do webhook (sent/delivered/read/failed)."""
    statuses = value.get('statuses')
    if not statuses or not isinstance(statuses, list):
        return

    valid_statuses = {choice.value for choice in Message.Status}

    for status_item in statuses:
        if not isinstance(status_item, dict):
            continue

        message_id = status_item.get('id')
        status_text = status_item.get('status')
        if not message_id or not status_text:
            continue

        if status_text not in valid_statuses:
            logger.warning(
                'Status WhatsApp desconhecido: %s (wamid=%s)',
                status_text,
                message_id,
            )
            continue

        try:
            message = Message.objects.get(external_id=message_id)
        except Message.DoesNotExist:
            logger.warning('Message não encontrada para wamid=%s', message_id)
            continue

        if message.status != status_text:
            message.status = status_text
            message.save(update_fields=['status', 'updated_at'])


def process_whatsapp_payload(payload: dict[str, Any], workspace_id: str) -> None:
    """
    Processa webhook WhatsApp Cloud API: mensagens inbound e status updates.

    Navega entry -> changes -> value.
    """
    for value in _iter_meta_values(payload):
        _process_inbound_messages(value, workspace_id)
        _process_message_statuses(value)


def send_whatsapp_message(phone: str, text: str) -> dict[str, Any]:
    """
    Envia mensagem de texto via WhatsApp Cloud API (Card #028).

    Raises:
        requests.exceptions.RequestException: falha de rede ou resposta HTTP da Meta.
    """
    phone_number_id = settings.WHATSAPP_PHONE_NUMBER_ID
    access_token = settings.WHATSAPP_ACCESS_TOKEN

    if not phone_number_id or not access_token:
        raise requests.exceptions.RequestException(
            'WHATSAPP_ACCESS_TOKEN ou WHATSAPP_PHONE_NUMBER_ID não configurados.',
        )

    url = (
        f'https://graph.facebook.com/{WHATSAPP_GRAPH_API_VERSION}/'
        f'{phone_number_id}/messages'
    )
    payload = {
        'messaging_product': 'whatsapp',
        'to': phone,
        'type': 'text',
        'text': {'body': text},
    }
    headers = {
        'Authorization': f'Bearer {access_token}',
        'Content-Type': 'application/json',
    }

    try:
        response = requests.post(url, json=payload, headers=headers, timeout=30)
        response.raise_for_status()
        return response.json()
    except requests.exceptions.RequestException as exc:
        logger.error('Falha ao enviar WhatsApp para %s: %s', phone, exc, exc_info=True)
        if getattr(exc, 'response', None) is not None:
            logger.error('Resposta Meta: %s', exc.response.text)
        raise
