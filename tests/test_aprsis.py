"""Tests for the APRS-IS client, run against a fake server on localhost."""

from __future__ import annotations

from collections.abc import Generator
import json
from pathlib import Path
import socket
import threading
import time

import pytest

from custom_components.aprs_send import aprsis
from custom_components.aprs_send.const import SOFTWARE_VERSION

HOST = "127.0.0.1"
CALLSIGN = "N0CALL-9"
PASSCODE = "13023"
PACKET = "N0CALL-9>APRS,TCPIP*:!4656.89N/00726.84E>Grüsse"
BANNER = b"# aprsc 2.1.19\r\n"
VERIFIED = b"# logresp N0CALL-9 verified, server T2TEST\r\n"

pytestmark = pytest.mark.usefixtures("socket_enabled")


class FakeServer:
    """Accept one client, play a script and record what the client sends."""

    def __init__(self) -> None:
        self.banner: list[bytes] = [BANNER]
        self.reply: list[bytes] = [VERIFIED]
        self.hang_up = False  # close right after the reply
        self.received = b""
        self._listener = socket.create_server((HOST, 0))
        self._listener.settimeout(5)
        self.port: int = self._listener.getsockname()[1]
        self._thread = threading.Thread(target=self._serve)
        self._thread.start()

    def _serve(self) -> None:
        try:
            conn, _ = self._listener.accept()
        except OSError:
            return
        with conn:
            conn.settimeout(5)
            try:
                self._play(conn, self.banner)
                while b"\n" not in self.received:
                    if not (chunk := conn.recv(1024)):
                        return
                    self.received += chunk
                self._play(conn, self.reply)
                if self.hang_up:
                    return
                while chunk := conn.recv(1024):
                    self.received += chunk
            except OSError:
                return

    @staticmethod
    def _play(conn: socket.socket, chunks: list[bytes]) -> None:
        for chunk in chunks:
            conn.sendall(chunk)
            time.sleep(0.02)

    @property
    def lines(self) -> list[str]:
        """Return all lines received, once the client has disconnected."""
        self._thread.join(5)
        assert not self._thread.is_alive()
        return self.received.decode().splitlines()

    def close(self) -> None:
        """Stop the server."""
        self._listener.close()
        self._thread.join(5)


@pytest.fixture
def server() -> Generator[FakeServer]:
    """Run a fake APRS-IS server."""
    fake = FakeServer()
    yield fake
    fake.close()


@pytest.fixture
def short_timeouts(monkeypatch: pytest.MonkeyPatch) -> None:
    """Do not wait long for a silent server."""
    monkeypatch.setattr(aprsis, "REPLY_TIMEOUT_S", 0.3)


def _send(server: FakeServer) -> None:
    aprsis.send_packet(CALLSIGN, PASSCODE, HOST, server.port, PACKET)


def test_software_version_matches_manifest() -> None:
    """The version announced at login is the one in the manifest."""
    manifest = json.loads(
        (Path(aprsis.__file__).parent / "manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["version"] == SOFTWARE_VERSION


def test_send_packet(server: FakeServer) -> None:
    """Login line and packet arrive complete and in order."""
    _send(server)
    assert server.lines == [
        f"user N0CALL-9 pass 13023 vers HAtoAPRS {SOFTWARE_VERSION}",
        PACKET,
    ]


def test_connection_only_logs_in(server: FakeServer) -> None:
    """The setup check does not transmit anything."""
    aprsis.test_connection(CALLSIGN, PASSCODE, HOST, server.port)
    assert len(server.lines) == 1


def test_fragmented_and_extra_lines(server: FakeServer) -> None:
    """Replies may be split anywhere and preceded by other comments."""
    server.banner = [b"# apr", b"sc 2.1.19\r", b"\n"]
    server.reply = [
        b"# keepalive\r\n# logresp N0CA",
        b"LL-9 veri",
        b"fied, server X\r\n",
    ]
    _send(server)
    assert server.lines[1:] == [PACKET]


@pytest.mark.parametrize(
    "reply",
    [
        b"# logresp N0CALL-9 unverified, server T2TEST\r\n",
        b"# logresp OTHER verified, server T2TEST\r\n",
        b"# logresp\r\n",
    ],
)
def test_login_rejected(server: FakeServer, reply: bytes) -> None:
    """Without a verified login nothing is sent."""
    server.reply = [reply]
    with pytest.raises(aprsis.AprsIsLoginError, match="logresp"):
        _send(server)
    assert len(server.lines) == 1


@pytest.mark.usefixtures("short_timeouts")
def test_no_login_reply_is_a_connection_error(server: FakeServer) -> None:
    """A silent server must not be mistaken for a wrong passcode."""
    server.reply = []
    with pytest.raises(aprsis.AprsIsConnectionError, match="no answer"):
        _send(server)


@pytest.mark.usefixtures("short_timeouts")
def test_no_banner(server: FakeServer) -> None:
    """A server that never greets is given up on."""
    server.banner = []
    with pytest.raises(aprsis.AprsIsConnectionError, match="no answer"):
        _send(server)


def test_server_full(server: FakeServer) -> None:
    """The reason the server gives before hanging up ends up in the error."""
    server.reply = [b"# Server full\r\n"]
    server.hang_up = True
    with pytest.raises(aprsis.AprsIsConnectionError, match="closed.*Server full"):
        _send(server)


def test_not_an_aprs_server(server: FakeServer) -> None:
    """No credentials are sent to something that is not APRS-IS."""
    server.banner = [b"220 mail.example.org ESMTP\r\n"]
    with pytest.raises(aprsis.AprsIsConnectionError, match="invalid banner"):
        _send(server)
    assert server.lines == []


def test_connection_refused(server: FakeServer, monkeypatch) -> None:
    """Socket errors are reported as connection errors."""
    server.close()
    monkeypatch.setattr(aprsis, "CONNECT_TIMEOUT_S", 1)
    with pytest.raises(aprsis.AprsIsConnectionError):
        _send(server)
