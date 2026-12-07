"""Worker independente para sincronização normativa às 06:30 e 18:30 BRT."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime

from app.auth.db import init_db
from app.legislative_pipeline import (
    init_pipeline_schema,
    next_scheduled_run,
    run_normative_sync,
)
from app.storage import init_app_db
from app.seeds.seed_sefaz_cstat import seed_sefaz_cstat

logger = logging.getLogger("cichon.legislative_worker")


async def run_worker() -> None:
    init_db()
    init_app_db()
    init_pipeline_schema()
    seed_sefaz_cstat()
    while True:
        scheduled = next_scheduled_run()
        delay = max(0.0, (scheduled - datetime.now(scheduled.tzinfo)).total_seconds())
        logger.info("Próxima sincronização normativa às %s.", scheduled.isoformat())
        await asyncio.sleep(delay)
        try:
            await asyncio.to_thread(run_normative_sync)
        except Exception:
            logger.exception("Falha no ciclo do worker normativo.")


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    asyncio.run(run_worker())


if __name__ == "__main__":
    main()
