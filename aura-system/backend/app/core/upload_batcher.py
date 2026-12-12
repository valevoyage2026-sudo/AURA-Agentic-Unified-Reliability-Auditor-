"""
Groups policy uploads that arrive close together and ingests them as one batch.

Each uploaded file is validated at once (bad files are rejected immediately), then waits for the
batch to close. A batch closes when no new file has arrived for UPLOAD_BATCH_WINDOW_SECONDS, or when
it has been open for UPLOAD_BATCH_MAX_WAIT_SECONDS, or when it holds UPLOAD_BATCH_MAX_FILES files.
Batches are per organization, so one organization's uploads never wait for or mix with another's.
Every caller still gets the result for its own file.
"""

import asyncio
import logging
from typing import Callable, Dict, List, Optional, Tuple

from app.core.config import settings

logger = logging.getLogger(__name__)


class _Batch:
    def __init__(self, loop: asyncio.AbstractEventLoop):
        self.items: List[Tuple[object, asyncio.Future]] = []
        self.opened_at = loop.time()
        self.timer: Optional[asyncio.TimerHandle] = None


class UploadBatcher:
    def __init__(self, ingest_batch: Callable[[List[object], str], List[object]]):
        """`ingest_batch(requests, org_id)` returns one result (or Exception) per request, in order."""
        self._ingest_batch = ingest_batch
        self._pending: Dict[str, _Batch] = {}

    async def submit(self, org_id: str, request: object):
        loop = asyncio.get_running_loop()
        batch = self._pending.get(org_id)
        if batch is None:
            batch = self._pending[org_id] = _Batch(loop)
        future: asyncio.Future = loop.create_future()
        batch.items.append((request, future))

        if batch.timer:
            batch.timer.cancel()
        waited = loop.time() - batch.opened_at
        delay = min(settings.UPLOAD_BATCH_WINDOW_SECONDS, max(settings.UPLOAD_BATCH_MAX_WAIT_SECONDS - waited, 0))
        if len(batch.items) >= settings.UPLOAD_BATCH_MAX_FILES:
            delay = 0
        batch.timer = loop.call_later(delay, lambda: asyncio.ensure_future(self._flush(org_id, batch)))
        return await future

    async def _flush(self, org_id: str, batch: _Batch) -> None:
        if self._pending.get(org_id) is batch:
            del self._pending[org_id]  # files arriving from now on start a new batch
        requests = [req for req, _ in batch.items]
        try:
            results = await asyncio.to_thread(self._ingest_batch, requests, org_id)
        except Exception as err:  # the whole batch failed
            logger.error(f"Batch ingest failed for {org_id}: {err}")
            results = [err] * len(requests)
        for (_, future), result in zip(batch.items, results):
            if future.done():
                continue
            if isinstance(result, Exception):
                future.set_exception(result)
            else:
                future.set_result(result)
