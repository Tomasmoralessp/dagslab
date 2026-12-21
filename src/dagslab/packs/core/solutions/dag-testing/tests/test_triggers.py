import asyncio
import importlib

from shop.triggers import FileReadyTrigger


def test_serialize_round_trip():
    trig = FileReadyTrigger("/tmp/x", poke_interval=1)
    path, kwargs = trig.serialize()
    module, name = path.rsplit(".", 1)
    again = getattr(importlib.import_module(module), name)(**kwargs)
    assert again.path == "/tmp/x" and again.poke_interval == 1


def test_fires_when_the_file_exists(tmp_path):
    marker = tmp_path / "_SUCCESS"
    marker.touch()

    async def first_event():
        return await FileReadyTrigger(str(marker), poke_interval=0.01).run().__anext__()

    event = asyncio.run(asyncio.wait_for(first_event(), timeout=5))
    assert event.payload == {"status": "ready", "path": str(marker)}
