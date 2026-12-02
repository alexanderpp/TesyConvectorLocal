"""Client for the local TESY JSON API."""

import asyncio
from dataclasses import dataclass
import math

import aiohttp


class TesyError(Exception):
    """The device is unreachable or returned an unusable response."""


class TesyConnectionError(TesyError):
    """The device dropped the connection or timed out."""


# Program mode follows the weekly schedule and has no local target command.
TEMPERATURE_COMMANDS = {
    "heating": "setTemp",
    "comfort": "setComfortTemp",
    "eco": "setEcoTemp",
    "sleep": "setSleepTemp",
}


@dataclass(frozen=True)
class Status:
    on: bool
    mode: str
    target: float | None
    duration: int | None

    @classmethod
    def from_response(cls, response):
        try:
            settings = response["payload"]
            power = settings["onOff"]["payload"]["status"]
            # Earlier devices may supply only onOff and setTemp.
            mode = settings.get("setMode", {"payload": {"name": "heating"}})["payload"]["name"]
            if power not in ("on", "off") or not isinstance(mode, str):
                raise ValueError
            target = duration = None
            if command := TEMPERATURE_COMMANDS.get(mode):
                preset = settings[command]["payload"]
                target = float(preset["temp"])
                if not math.isfinite(target) or isinstance(preset["temp"], bool):
                    raise ValueError
                if mode in ("eco", "sleep"):
                    duration = preset["time"]
                    if type(duration) is not int or duration < 0:
                        raise ValueError
            return cls(power == "on", mode, target, duration)
        except (KeyError, AttributeError, ValueError, TypeError) as err:
            raise TesyError("Invalid convector status") from err


class TesyConvector:
    def __init__(self, ip_address, session):
        self.base_url = f"http://{ip_address}"
        self.session = session
        self._lock = asyncio.Lock()

    async def _request(self, endpoint, payload):
        try:
            async with self.session.post(
                f"{self.base_url}/{endpoint}",
                json=payload,
                headers={"Connection": "close"},
                allow_redirects=False,
                timeout=aiohttp.ClientTimeout(total=8),
            ) as response:
                if response.status != 200:
                    raise TesyError(f"{endpoint} returned HTTP {response.status}")
                body = await response.json(content_type=None)
        except (aiohttp.ClientConnectionError, TimeoutError) as err:
            raise TesyConnectionError(f"{endpoint} connection failed: {err}") from err
        except (aiohttp.ClientError, ValueError) as err:
            raise TesyError(f"{endpoint} request failed: {err}") from err
        if not isinstance(body, dict) or body.get("code", 200) != 200:
            raise TesyError(f"Device rejected {endpoint}")
        return body

    async def _read_status(self):
        try:
            response = await self._request("getStatus", {})
        except TesyConnectionError:
            # The embedded server sometimes drops adjacent requests.
            await asyncio.sleep(0.5)
            response = await self._request("getStatus", {})
        return Status.from_response(response)

    async def get_status(self):
        async with self._lock:
            return await self._read_status()

    async def set_power(self, on):
        async with self._lock:
            await self._request("onOff", {"status": "on" if on else "off"})

    async def set_mode(self, mode):
        async with self._lock:
            await self._request("setMode", {"name": mode})

    async def set_temperature(self, temperature):
        async with self._lock:
            # The panel may have changed presets since HA last polled.
            status = await self._read_status()
            command = TEMPERATURE_COMMANDS.get(status.mode)
            if command is None:
                raise TesyError(f"No editable target in {status.mode} mode")
            payload = {"temp": temperature}
            if status.duration is not None:
                payload["time"] = status.duration
            await self._request(command, payload)
