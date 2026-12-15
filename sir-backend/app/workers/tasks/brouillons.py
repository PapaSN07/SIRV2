"""Purge horaire des brouillons de saisie créés il y a plus de 48 heures (demande SENELEC du 15/12/2026)."""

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
    logger.info("Brouillons de saisie de plus de 48 h supprimés : %s", nombre)
    return nombre
