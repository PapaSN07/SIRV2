"""Purge quotidienne des brouillons de saisie (décision SENELEC du 03/12/2026 : brouillons de la journée)."""

from __future__ import annotations

import asyncio
import logging

from app.workers.celery_app import celery_app
from app.workers.db import WorkerSessionLocal

logger = logging.getLogger(__name__)


async def _purger() -> int:
    from app.services import brouillon_interruption_service

    async with WorkerSessionLocal() as db:
        return await brouillon_interruption_service.purger(db)


@celery_app.task(name="purger_brouillons_interruption")
def purger_brouillons_interruption_task() -> int:
    nombre = asyncio.run(_purger())
    logger.info("Brouillons de saisie des jours passés supprimés : %s", nombre)
    return nombre
