"""Trigger that waits, in the triggerer, until a file exists."""
from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator
from typing import Any

from airflow.triggers.base import BaseTrigger, TriggerEvent


class FileReadyTrigger(BaseTrigger):
    def __init__(self, path: str, poke_interval: float = 5.0) -> None:
        super().__init__()
        self.path = path
        self.poke_interval = poke_interval

    def serialize(self) -> tuple[str, dict[str, Any]]:
        return ("shop.triggers.FileReadyTrigger",
                {"path": self.path, "poke_interval": self.poke_interval})

    async def run(self) -> AsyncIterator[TriggerEvent]:
        while not os.path.exists(self.path):
            await asyncio.sleep(self.poke_interval)
        yield TriggerEvent({"status": "ready", "path": self.path})
