"""Minimal APRS-IS client: log in, send one packet, disconnect.

Like aprs.py this module is synchronous and free of Home Assistant imports.
All functions block and must be executed in an executor thread by the caller.
"""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
import logging
import socket
import time

from .const import SOFTWARE_NAME, SOFTWARE_VERSION

_LOGGER = logging.getLogger(__name__)

CONNECT_TIMEOUT_S = 15.0
# Time the server has to send its banner, and again to answer the login.
REPLY_TIMEOUT_S = 10.0
# Time the server has to close its side after we are done.
CLOSE_TIMEOUT_S = 2.0


class AprsIsError(Exception):
    """Base class for APRS-IS errors."""


class AprsIsConnectionError(AprsIsError):
    """The server is unreachable or does not behave like an APRS-IS server."""


class AprsIsLoginError(AprsIsError):
    """The server answered, but did not accept callsign and passcode."""


class _LineReader:
    """Read CR/LF terminated lines, however the network chops them up."""

    def __init__(self, sock: socket.socket) -> None:
        self._sock = sock
        self._buffer = b""

    def readline(self, deadline: float) -> str:
        """Return the next line; raise on timeout or when the server hangs up."""
        while b"\n" not in self._buffer:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise AprsIsConnectionError("no answer from server")
            self._sock.settimeout(remaining)
            try:
                chunk = self._sock.recv(1024)
            except TimeoutError as err:
                raise AprsIsConnectionError("no answer from server") from err
            if not chunk:
                raise AprsIsConnectionError("server closed the connection")
            self._buffer += chunk
        line, self._buffer = self._buffer.split(b"\n", 1)
        return line.decode("latin-1").strip()


def _login(sock: socket.socket, callsign: str, passcode: str) -> None:
    """Wait for the banner, log in and check the server's verdict."""
    reader = _LineReader(sock)
    banner = reader.readline(time.monotonic() + REPLY_TIMEOUT_S)
    _LOGGER.debug("Banner: %s", banner)
    if not banner.startswith("#"):
        raise AprsIsConnectionError("not an APRS-IS server (invalid banner)")

    sock.sendall(
        f"user {callsign} pass {passcode} "
        f"vers {SOFTWARE_NAME} {SOFTWARE_VERSION}\r\n".encode()
    )

    # Expected: "# logresp HB9XX-9 verified, server T2SWISS". Other comment
    # lines may come first, e.g. "# Server full" before the server hangs up.
    deadline = time.monotonic() + REPLY_TIMEOUT_S
    last_line = ""
    while True:
        try:
            line = reader.readline(deadline)
        except AprsIsConnectionError as err:
            if last_line:
                raise AprsIsConnectionError(f"{err} ({last_line})") from err
            raise
        _LOGGER.debug("Server: %s", line)
        fields = line.lstrip("# ").split()
        if line.startswith("#") and fields and fields[0] == "logresp":
            break
        last_line = line

    if (
        len(fields) < 3
        or fields[1].upper() != callsign.upper()
        or fields[2].rstrip(",") != "verified"
    ):
        raise AprsIsLoginError(line)


def _finish(sock: socket.socket) -> None:
    """Close in an orderly way so that data just sent is not lost.

    Closing a socket with unread input resets the connection, and the server
    may then discard our packet. So signal the end of our data first and read
    until the server hangs up as well.
    """
    deadline = time.monotonic() + CLOSE_TIMEOUT_S
    try:
        sock.shutdown(socket.SHUT_WR)
        while (remaining := deadline - time.monotonic()) > 0:
            sock.settimeout(remaining)
            if not sock.recv(1024):
                break
    except OSError:
        pass  # Everything is sent; how the connection ends does not matter.


@contextmanager
def _session(
    callsign: str, passcode: str, host: str, port: int
) -> Generator[socket.socket]:
    """Provide a logged-in connection; network errors become AprsIsConnectionError."""
    try:
        with socket.create_connection((host, port), CONNECT_TIMEOUT_S) as sock:
            _login(sock, callsign, passcode)
            sock.settimeout(REPLY_TIMEOUT_S)
            yield sock
            _finish(sock)
    except OSError as err:
        raise AprsIsConnectionError(str(err) or type(err).__name__) from err


def send_packet(
    callsign: str, passcode: str, host: str, port: int, packet: str
) -> None:
    """Open an APRS-IS connection, send one packet and close again.

    Raises AprsIsLoginError on bad credentials and AprsIsConnectionError on
    network problems.
    """
    with _session(callsign, passcode, host, port) as sock:
        sock.sendall(packet.encode() + b"\r\n")


def test_connection(callsign: str, passcode: str, host: str, port: int) -> None:
    """Log in to APRS-IS once to verify credentials and reachability.

    Raises the same exceptions as send_packet.
    """
    with _session(callsign, passcode, host, port):
        pass
