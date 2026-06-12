"""
Tarefas Celery do omnichannel (Card #036).

Responsabilidade única: receber o payload bruto do webhook, repassar para
o serviço de domínio e garantir que o endpoint HTTP nunca bloqueie.

Política de retry:
  - Máximo de 3 tentativas automáticas após falha.
  - Back-off exponencial: 60s → 120s → 240s entre tentativas.
  - Apenas exceções inesperadas disparam retry; erros de validação de payload
    (ValueError) são descartados imediatamente sem retry para evitar fila infinita.
"""
from __future__ import annotations

import logging
from typing import Any

from celery import shared_task
from celery.exceptions import MaxRetriesExceededError

logger = logging.getLogger(__name__)

# Constantes de retry
_MAX_RETRIES = 3
_RETRY_BACKOFF_BASE = 60  # segundos


@shared_task(
    name='omnichannel.process_whatsapp_webhook',
    bind=True,               # injeta `self` para acessar self.retry()
    max_retries=_MAX_RETRIES,
    acks_late=True,          # só confirma a mensagem ao broker APÓS execução bem-sucedida
    reject_on_worker_lost=True,  # recoloca na fila se o worker morrer no meio do processamento
)
def process_whatsapp_webhook_task(
    self,
    payload: dict[str, Any],
    workspace_id: str,
) -> None:
    """
    Processa payload de webhook do WhatsApp em background.

    Nunca deve ser chamada diretamente — use `.delay()` ou `.apply_async()`.
    O endpoint HTTP faz `.delay()` e responde 200 OK imediatamente à Meta,
    independente do tempo de processamento aqui.

    Args:
        payload:      Corpo JSON completo recebido do webhook da Meta.
        workspace_id: UUID do Workspace dono deste número de WhatsApp.
    """
    logger.info(
        '[webhook] Iniciando processamento | workspace=%s | tentativa=%d/%d',
        workspace_id,
        self.request.retries + 1,
        _MAX_RETRIES + 1,
    )

    # Validação mínima antes de qualquer I/O — falha aqui não faz retry.
    if not isinstance(payload, dict):
        logger.error(
            '[webhook] Payload inválido descartado (não é dict) | workspace=%s',
            workspace_id,
        )
        return

    if not workspace_id:
        logger.error('[webhook] workspace_id ausente — payload descartado.')
        return

    try:
        from omnichannel.services import process_whatsapp_payload

        process_whatsapp_payload(payload, workspace_id)

        logger.info(
            '[webhook] Processamento concluído com sucesso | workspace=%s',
            workspace_id,
        )

    except ValueError as exc:
        # Erro de dados/validação: não tem sentido repetir, descarta.
        logger.error(
            '[webhook] Erro de validação — payload descartado sem retry | '
            'workspace=%s | erro=%s',
            workspace_id,
            exc,
        )

    except MaxRetriesExceededError:
        # Todas as tentativas esgotadas — registra e descarta.
        logger.critical(
            '[webhook] Máximo de retries atingido — payload perdido | workspace=%s',
            workspace_id,
        )

    except Exception as exc:  # noqa: BLE001
        # Erro inesperado (rede, banco, API da Meta): agenda retry com back-off.
        retry_in = _RETRY_BACKOFF_BASE * (2 ** self.request.retries)  # 60s, 120s, 240s
        logger.warning(
            '[webhook] Erro inesperado | workspace=%s | erro=%s | '
            'retry %d/%d em %ds',
            workspace_id,
            exc,
            self.request.retries + 1,
            _MAX_RETRIES,
            retry_in,
            exc_info=True,
        )
        raise self.retry(exc=exc, countdown=retry_in)
