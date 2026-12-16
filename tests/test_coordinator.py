"""Tests for HAL coordinator polling and command coordination."""

# The suite uses unittest's IsolatedAsyncioTestCase rather than pytest.
# ruff: noqa: PT009

from __future__ import annotations

import asyncio
import unittest

from custom_components.hal.coordinator import HALDataUpdateCoordinator, HALZoneState

ZONE_2 = 2


class FakeConfigEntry:
    """Minimal config entry for coordinator tests."""

    title = "Test HAL"

    def async_on_unload(self, callback: object) -> None:
        """Accept coordinator shutdown registration."""


class FakeHALClient:
    """HAL client with controllable reads for concurrency tests."""

    def __init__(self) -> None:
        """Initialize simulated zone states."""
        self.states = {
            1: {"power": "01", "source": "01", "volume": "10", "mute": "00"},
            2: {"power": "01", "source": "02", "volume": "20", "mute": "00"},
        }
        self.events: list[str] = []
        self.zone_1_read_started = asyncio.Event()
        self.release_zone_1_read = asyncio.Event()
        self.read_counts: dict[int, int] = {}
        self.read_state: dict[str, str] = {}
        self.change_zone_2_after_first_read = False

    def is_connected(self) -> bool:
        """Report an established connection."""
        return True

    async def connect(self) -> bool:
        """Simulate a successful connection."""
        return True

    async def get_zone_info(self, zone: str) -> bool:
        """Return a snapshot, optionally pausing the first zone read."""
        zone_id = int(zone)
        read_count = self.read_counts.get(zone_id, 0) + 1
        self.read_counts[zone_id] = read_count
        snapshot = dict(self.states[zone_id])
        self.events.append(f"read-start:{zone_id}:{snapshot['volume']}")

        if zone_id == 1 and read_count == 1:
            self.zone_1_read_started.set()
            await self.release_zone_1_read.wait()

        self.read_state = snapshot
        self.events.append(f"read-end:{zone_id}:{snapshot['volume']}")

        if (
            zone_id == ZONE_2
            and read_count == 1
            and self.change_zone_2_after_first_read
        ):
            self.states[zone_id]["volume"] = "81"

        return True

    def get_power(self, zone_id: int) -> str:
        """Return power from the last read snapshot."""
        del zone_id
        return self.read_state["power"]

    def get_source(self, zone_id: int) -> str:
        """Return source from the last read snapshot."""
        del zone_id
        return self.read_state["source"]

    def get_volume(self, zone_id: int) -> str:
        """Return volume from the last read snapshot."""
        del zone_id
        return self.read_state["volume"]

    def get_mute(self, zone_id: int) -> str:
        """Return mute state from the last read snapshot."""
        del zone_id
        return self.read_state["mute"]

    async def set_volume(self, zone: str, volume: int) -> bool:
        """Simulate changing a zone's volume."""
        zone_id = int(zone)
        self.events.append(f"command:{zone_id}:{volume}")
        self.states[zone_id]["volume"] = str(volume)
        return True


class HALCoordinatorTests(unittest.IsolatedAsyncioTestCase):
    """Verify full polls yield to commands without losing fresh state."""

    def setUp(self) -> None:
        """Create a coordinator and simulated client."""
        self.client = FakeHALClient()
        self.coordinator = HALDataUpdateCoordinator(
            object(),
            FakeConfigEntry(),
            self.client,
            (1, 2),
        )
        self.coordinator.data = {
            1: HALZoneState("01", "01", "10", "00"),
            2: HALZoneState("01", "02", "20", "00"),
        }

    async def _poll_with_command(self, zone_id: int) -> dict[int, HALZoneState]:
        """Run a poll and queue a command while its first zone read is active."""
        poll_task = asyncio.create_task(
            self.coordinator._async_update_data()  # noqa: SLF001
        )
        command_started = asyncio.Event()

        async def run_command() -> bool:
            """Signal that the command is queued, then execute it."""
            command_started.set()
            return await self.coordinator.async_execute_command(
                zone_id,
                lambda: self.client.set_volume(str(zone_id), 80),
            )

        command_task: asyncio.Task[bool] | None = None
        try:
            await asyncio.wait_for(self.client.zone_1_read_started.wait(), timeout=1)
            command_task = asyncio.create_task(run_command())
            await asyncio.wait_for(command_started.wait(), timeout=1)
            self.client.release_zone_1_read.set()

            poll_data = await poll_task
            self.assertTrue(await command_task)
            return poll_data
        finally:
            self.client.release_zone_1_read.set()
            tasks = [poll_task]
            if command_task is not None:
                tasks.append(command_task)
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def test_command_runs_between_zone_polls_and_keeps_fresh_state(self) -> None:
        """A command readback wins if the full poll read that zone earlier."""
        poll_data = await self._poll_with_command(zone_id=1)

        self.assertEqual(poll_data[1].volume, "80")
        self.assertLess(
            self.client.events.index("command:1:80"),
            self.client.events.index("read-start:2:20"),
        )
        self.assertLess(
            self.client.events.index("read-start:1:80"),
            self.client.events.index("read-start:2:20"),
        )

    async def test_later_full_poll_result_replaces_command_readback(self) -> None:
        """A later poll read wins when the zone had not yet been polled."""
        self.client.change_zone_2_after_first_read = True

        poll_data = await self._poll_with_command(zone_id=2)

        self.assertEqual(poll_data[2].volume, "81")
        self.assertIn("read-start:2:80", self.client.events)
        self.assertIn("read-start:2:81", self.client.events)


if __name__ == "__main__":
    unittest.main()
