"""Zone status on MRC88 units that reject ``?{zone}ZD+`` and end replies with NUL."""

from __future__ import annotations

import asyncio
import os
import pty
import threading
import tty

import pytest

from pyxantech import async_get_amp_controller, get_amp_controller

EXPECTED = {
    'zone': 1, 'power': True, 'source': 1, 'volume': 32, 'mute': False,
    'treble': 7, 'bass': 7, 'balance': 32,
}
SETTINGS = ('PR1', 'SS1', 'VO32', 'MU0', 'TR7', 'BS7', 'BA32')
SINGLE = {f'?1{setting[:2]}+': f'?1{setting}+' for setting in SETTINGS}
COMBINED = {'?1ZD+': f'#1ZS {" ".join(SETTINGS)} LS0 PS0+'}


class FakeAmp:
    """Answers on a pty the way an MRC88 does."""

    def __init__(self, supports_zd: bool, eol: bytes) -> None:
        self.supports_zd = supports_zd
        self.eol = eol
        self.replies = {**SINGLE, '!1SS1+': 'OK', **(COMBINED if supports_zd else {})}
        self.requests: list[str] = []
        self._fd, slave = pty.openpty()
        tty.setraw(slave)
        self.port = os.ttyname(slave)
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self) -> None:
        buffer = b''
        while True:
            buffer += os.read(self._fd, 64)
            while b'+' in buffer:
                request, buffer = buffer.split(b'+', 1)
                self.requests.append(request.decode() + '+')
                reply = self.replies.get(self.requests[-1], 'ERROR')
                os.write(self._fd, reply.encode() + self.eol)


@pytest.fixture(params=[(True, b'\r'), (False, b'\0'), (False, b'\r'), (True, b'\0')])
def amp(request: pytest.FixtureRequest) -> FakeAmp:
    return FakeAmp(*request.param)


def check(amp: FakeAmp, *statuses: dict) -> None:
    for status in statuses:
        assert {key: status[key] for key in EXPECTED} == EXPECTED
    if amp.supports_zd:
        assert amp.requests == ['?1ZD+', '!1SS1+', '?1ZD+']
    else:
        # ZD is tried once, then not again
        assert amp.requests == ['?1ZD+', *SINGLE, '!1SS1+', *SINGLE]


async def test_async_zone_status(amp: FakeAmp) -> None:
    control = await async_get_amp_controller(
        'xantech8', amp.port, asyncio.get_running_loop()
    )
    first = await control.zone_status(1)
    await control.set_source(1, 1)
    check(amp, first, await control.zone_status(1))


def test_sync_zone_status(amp: FakeAmp) -> None:
    control = get_amp_controller('xantech8', amp.port)
    first = control.zone_status(1)
    control.set_source(1, 1)
    check(amp, first, control.zone_status(1))
