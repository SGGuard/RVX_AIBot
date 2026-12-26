import asyncio
import hashlib
import json
import logging
from pathlib import Path
from tempfile import NamedTemporaryFile


logger = logging.getLogger("rvx_bot")


class WelcomePhoto:
    def __init__(self, image: Path, cache: Path) -> None:
        self.cache = cache
        self.uploading = False
        self.upload_after = 0.0
        self._write_lock = asyncio.Lock()
        self._record: dict = {}
        try:
            self.image = image.read_bytes()
        except OSError:
            self.image = b""
        self._digest = hashlib.sha256(self.image).hexdigest()
        try:
            record = json.loads(cache.read_text(encoding="utf-8"))
            if isinstance(record, dict) and record.get("digest") == self._digest:
                self._record = record
        except (OSError, ValueError):
            pass

    def file_id(self, bot_id: int) -> str | None:
        file_id = self._record.get("file_id")
        if self.image and self._record.get("bot_id") == bot_id and isinstance(file_id, str):
            return file_id or None
        return None

    async def remember(self, bot_id: int, file_id: str | None, *, replacing: str | None = None) -> bool:
        async with self._write_lock:
            if replacing is not None and self.file_id(bot_id) != replacing:
                return False
            self._record = {"bot_id": bot_id, "digest": self._digest, "file_id": file_id}
            try:
                await asyncio.to_thread(self._write, self._record)
            except OSError as error:
                logger.warning("Telegram welcome photo cache write failed (%s).", type(error).__name__)
                return False
            return True

    def _write(self, record: dict) -> None:
        temporary = None
        try:
            with NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.cache.parent, delete=False) as handle:
                temporary = Path(handle.name)
                json.dump(record, handle)
            temporary.replace(self.cache)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
