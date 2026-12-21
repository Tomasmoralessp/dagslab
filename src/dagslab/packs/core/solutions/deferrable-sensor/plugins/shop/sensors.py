"""Deferrable sensor: frees its worker slot while it waits for a marker file."""
from __future__ import annotations

import os
from collections.abc import Sequence
from datetime import timedelta

from airflow.sdk import BaseSensorOperator

from shop.triggers import FileReadyTrigger


class FileReadySensor(BaseSensorOperator):
    template_fields: Sequence[str] = ("path",)

    def __init__(self, *, path: str, poke_interval: float = 5.0, **kwargs) -> None:
        super().__init__(poke_interval=poke_interval, **kwargs)
        self.path = path

    def poke(self, context) -> bool:
        return os.path.exists(self.path)

    def execute(self, context) -> None:
        if self.poke(context):
            return
        self.defer(trigger=FileReadyTrigger(self.path, self.poke_interval),
                   method_name="execute_complete",
                   timeout=timedelta(seconds=self.timeout))

    def execute_complete(self, context, event: dict | None = None) -> str:
        if not event or event.get("status") != "ready":
            raise RuntimeError(f"unexpected trigger event: {event}")
        self.log.info("ready: %s", event["path"])
        return event["path"]
