"""Work that must not delay the ordered consumer: embedding the description and writing it back to the frame row."""
from __future__ import annotations
import asyncio

from app.config import settings
from app.ingest.embed import embed


class SideTasks:
    def __init__(self) -> None:
        self.sem = asyncio.Semaphore(settings.side_task_concurrency)
        self.tasks: set[asyncio.Task] = set()

    def spawn(self, coro) -> None:
        t = asyncio.create_task(self._run(coro))
        self.tasks.add(t)
        t.add_done_callback(self.tasks.discard)

    async def _run(self, coro):
        async with self.sem:
            return await coro

    async def drain(self) -> None:
        if self.tasks:
            await asyncio.gather(*list(self.tasks), return_exceptions=True)


async def embed_and_update(store, frame_id: int, text: str) -> None:
    vec = await asyncio.to_thread(embed, text)
    store.update_frame_media(frame_id, embedding=vec)


async def upload_and_update(store, frame_id: int, video_id: str, name: str, local_path: str) -> None:
    """Copy the frame JPG to object storage and point the row at it. On failure the row keeps its local /static URL.
    No commit here (like embed_and_update): the job commits once all side tasks have drained."""
    from app import media
    url = await asyncio.to_thread(media.upload_file, video_id, name, local_path)
    if url:
        store.update_frame_media(frame_id, image_url=url)
