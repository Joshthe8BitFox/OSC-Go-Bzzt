from __future__ import annotations

import json
import os
import socket
import struct
import threading
import time
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


def _read_string(data: bytes, offset: int) -> tuple[str, int]:
    end = data.index(0, offset)
    value = data[offset:end].decode("utf-8", errors="replace")
    return value, (end + 4) & ~3


def parse_packet(data: bytes) -> Iterator[tuple[str, Any]]:
    if data.startswith(b"#bundle\x00"):
        offset = 16
        while offset + 4 <= len(data):
            size = struct.unpack_from(">I", data, offset)[0]
            offset += 4
            yield from parse_packet(data[offset : offset + size])
            offset += size
        return
    if not data.startswith(b"/"):
        return
    try:
        address, offset = _read_string(data, 0)
        tags, offset = _read_string(data, offset)
        values: list[Any] = []
        for tag in tags.lstrip(","):
            if tag == "f": values.append(struct.unpack_from(">f", data, offset)[0]); offset += 4
            elif tag == "i": values.append(struct.unpack_from(">i", data, offset)[0]); offset += 4
            elif tag == "h": values.append(struct.unpack_from(">q", data, offset)[0]); offset += 8
            elif tag == "s": value, offset = _read_string(data, offset); values.append(value)
            elif tag == "T": values.append(True)
            elif tag == "F": values.append(False)
            else: return
        yield address, values[0] if len(values) == 1 else values
    except (ValueError, IndexError, struct.error):
        return


class OSCListener:
    """Driver-free OSCQuery receiver using its own ephemeral UDP port."""

    def __init__(self, host: str, port: int, callback: Callable[[str, Any], None], status: Callable[[str], None], mode: str = "oscquery"):
        self.host, self.callback, self.status = host, callback, status
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._socket: socket.socket | None = None
        self._http: ThreadingHTTPServer | None = None
        self._http_thread: threading.Thread | None = None
        self._zeroconf: Any = None
        self._services: list[Any] = []

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="osc-listener", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        try:
            from zeroconf import ServiceInfo, Zeroconf

            osc_ip = self._local_ipv4()
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.bind(("0.0.0.0", 0))
            sock.settimeout(0.25)
            self._socket = sock
            osc_port = sock.getsockname()[1]

            handler = self._make_query_handler(osc_ip, osc_port, self.status)
            self._http = ThreadingHTTPServer(("127.0.0.1", 0), handler)
            query_port = self._http.server_address[1]
            self._http_thread = threading.Thread(target=self._http.serve_forever, name="oscquery-http", daemon=True)
            self._http_thread.start()

            suffix = f"{os.getpid()}"
            query_address = socket.inet_aton("127.0.0.1")
            osc_address = socket.inet_aton(osc_ip)
            query_info = ServiceInfo(
                "_oscjson._tcp.local.", f"OSC-Go-Bzzt-{suffix}._oscjson._tcp.local.",
                addresses=[query_address], port=query_port, server="osc-go-bzzt.local.",
            )
            osc_info = ServiceInfo(
                "_osc._udp.local.", f"OSC-Go-Bzzt-{suffix}._osc._udp.local.",
                addresses=[osc_address], port=osc_port, server="osc-go-bzzt.local.",
            )
            self._zeroconf = Zeroconf()
            self._services = [query_info, osc_info]
            for service in self._services:
                self._zeroconf.register_service(service)
            self.status(f"OSCQuery advertised; waiting for VRChat at {osc_ip}:{osc_port}")

            last_datagram: bytes | None = None
            last_datagram_at = 0.0
            while not self._stop.is_set():
                try:
                    data, _sender = sock.recvfrom(65535)
                except TimeoutError:
                    continue
                # Some VRChat/OSCQuery interface combinations deliver the same
                # datagram twice a few milliseconds apart. Do not let that
                # double-trigger a mapping or a connected device.
                received_at = time.monotonic()
                if data == last_datagram and received_at - last_datagram_at < 0.008:
                    continue
                last_datagram, last_datagram_at = data, received_at
                for address_name, value in parse_packet(data):
                    self.callback(address_name, value)
        except (ImportError, OSError, RuntimeError) as exc:
            if not self._stop.is_set():
                self.status(f"OSCQuery unavailable: {exc}")
        finally:
            self._cleanup()

    @staticmethod
    def _local_ipv4() -> str:
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            probe.connect(("192.0.2.1", 9))
            return str(probe.getsockname()[0])
        except OSError:
            return socket.gethostbyname(socket.gethostname())
        finally:
            probe.close()

    @staticmethod
    def _make_query_handler(osc_ip: str, osc_port: int, status_callback: Callable[[str], None] | None = None) -> type[BaseHTTPRequestHandler]:
        parameters = {"FULL_PATH": "/avatar/parameters", "ACCESS": 0, "CONTENTS": {}}
        change = {"FULL_PATH": "/avatar/change", "ACCESS": 2, "TYPE": "s"}
        avatar = {"FULL_PATH": "/avatar", "ACCESS": 0,
                  "CONTENTS": {"change": change, "parameters": parameters}}
        root = {
            "FULL_PATH": "/", "ACCESS": 0,
            "CONTENTS": {"avatar": avatar},
        }
        # The ?HOST_INFO response is the object itself. Wrapping this inside a
        # HOST_INFO key lets VRChat discover us, but it rejects the endpoint.
        host_info = {
            "NAME": "OSC-Go-Bzzt",
            "EXTENSIONS": {
                "ACCESS": True,
                "CLIPMODE": False,
                "RANGE": False,
                "TYPE": True,
                "VALUE": False,
            },
            "OSC_IP": osc_ip,
            "OSC_PORT": osc_port,
            "OSC_TRANSPORT": "UDP",
        }

        class QueryHandler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                if status_callback is not None:
                    status_callback(f"OSCQuery request received: {self.path}")
                if "HOST_INFO" in self.path:
                    payload, status = host_info, 200
                elif self.path.split("?", 1)[0].rstrip("/") == "/avatar":
                    payload, status = avatar, 200
                elif self.path.split("?", 1)[0].rstrip("/") == "/avatar/change":
                    payload, status = change, 200
                elif self.path.split("?", 1)[0].rstrip("/") == "/avatar/parameters":
                    payload, status = parameters, 200
                elif self.path.split("?", 1)[0] in ("", "/"):
                    payload, status = root, 200
                else:
                    payload, status = {"error": "not found"}, 404
                encoded = json.dumps(payload, separators=(",", ":")).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(encoded)))
                self.end_headers()
                self.wfile.write(encoded)

            def log_message(self, format: str, *args: Any) -> None:
                return

        return QueryHandler

    def _cleanup(self) -> None:
        if self._zeroconf is not None:
            for service in self._services:
                try: self._zeroconf.unregister_service(service)
                except Exception: pass
            self._zeroconf.close()
            self._zeroconf = None
        if self._http is not None:
            self._http.shutdown(); self._http.server_close(); self._http = None
        if self._socket is not None:
            self._socket.close(); self._socket = None

    def stop(self) -> None:
        self._stop.set()
        if self._socket is not None:
            self._socket.close()
