"""Tests for status replies that arrive under another code.

The SGS01 plant sensor (gvygg3m8) answers FUN_SENDER_DEVICE_STATUS with
FUN_SENDER_DPS and a one-byte result. Only that exact shape may stand in for
the expected code; every other mismatch is still rejected.
"""

# pylint: disable=protected-access, redefined-outer-name
from __future__ import annotations

import asyncio
from collections.abc import Callable, Coroutine
from typing import Any

import pytest

from custom_components.tuya_ble.tuya_ble.const import TuyaBLECode
from custom_components.tuya_ble.tuya_ble.exceptions import (
    TuyaBLEDataFormatError,
    TuyaBLEDeviceError,
)
from tests.protocol_harness import ProtocolHarness, encrypt_payload, frame_packet0


def status_reply(h: ProtocolHarness, code: TuyaBLECode, data: bytes) -> bytes:
    """Return an encrypted reply to the first request, sent under code."""
    assert h.device._session_key is not None
    return frame_packet0(encrypt_payload(h.device._session_key, 5, 1, 1, code, data))


async def conclude(coro: Coroutine[Any, Any, None], feed: Callable[[], None]) -> None:
    """Run a coroutine while feeding notifications into the device."""
    task = asyncio.ensure_future(coro)
    await asyncio.sleep(0)
    feed()
    await task


@pytest.fixture
async def h() -> ProtocolHarness:
    """Build a protocol harness with notifications registered."""
    harness = ProtocolHarness()
    await harness.register_notify()
    return harness


async def test_status_result_under_dps_code_completes_update(
    h: ProtocolHarness,
) -> None:
    """A zero result under the DP write code completes the status request."""
    resp = status_reply(h, TuyaBLECode.FUN_SENDER_DPS, b"\x00")
    await conclude(h.device.update(), lambda: h.notify(resp))
    assert not h.device._input_expected_responses
    assert not h.device._input_expected_codes


async def test_status_refusal_under_dps_code_raises(h: ProtocolHarness) -> None:
    """A non-zero result under the DP write code is still a refusal."""
    resp = status_reply(h, TuyaBLECode.FUN_SENDER_DPS, b"\x01")
    with pytest.raises(TuyaBLEDeviceError):
        await conclude(h.device.update(), lambda: h.notify(resp))


@pytest.mark.parametrize(
    ("expected", "code", "data"),
    [
        (TuyaBLECode.FUN_SENDER_DEVICE_STATUS, TuyaBLECode.FUN_SENDER_DPS, b"\0\0"),
        (TuyaBLECode.FUN_SENDER_DEVICE_STATUS, TuyaBLECode.FUN_SENDER_PAIR, b"\0"),
        (TuyaBLECode.FUN_SENDER_PAIR, TuyaBLECode.FUN_SENDER_DPS, b"\0"),
    ],
)
async def test_other_reply_code_mismatches_stay_rejected(
    h: ProtocolHarness, expected: TuyaBLECode, code: TuyaBLECode, data: bytes
) -> None:
    """Only a one-byte status result may stand in for the status code."""
    pending = asyncio.get_running_loop().create_future()
    h.device._input_expected_responses[7] = pending
    h.device._input_expected_codes[7] = expected
    with pytest.raises(TuyaBLEDataFormatError):
        h.device._handle_command_or_response(3, 7, code, data)
    assert not pending.done()
