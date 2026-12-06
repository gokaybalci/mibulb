"""Minimal miIO client: the encrypted UDP protocol Xiaomi devices speak on port 54321.

Packet: 32-byte header (magic 0x2131, total length, unknown, device id, stamp, md5 checksum)
followed by the JSON command, AES-128-CBC encrypted with key = md5(token), iv = md5(key + token).
The checksum is md5(header[:16] + token + encrypted payload).
"""
import hashlib
import json
import random
import socket
import struct
import time

from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

PORT = 54321
HELLO = bytes.fromhex("21310020" + "ff" * 28)


def _cipher(token):
    key = hashlib.md5(token).digest()
    return Cipher(algorithms.AES(key), modes.CBC(hashlib.md5(key + token).digest()))


def encrypt(token, plain):
    p = padding.PKCS7(128).padder()
    e = _cipher(token).encryptor()
    return e.update(p.update(plain) + p.finalize()) + e.finalize()


def decrypt(token, data):
    d = _cipher(token).decryptor()
    u = padding.PKCS7(128).unpadder()
    return u.update(d.update(data) + d.finalize()) + u.finalize()


def pack(token, device_id, stamp, payload):
    """Build a full packet around an already encrypted payload."""
    head = struct.pack(">HHIII", 0x2131, 32 + len(payload), 0, device_id, stamp)
    return head + hashlib.md5(head + token + payload).digest() + payload


def parse_header(data):
    """Returns (device_id, stamp) from a reply's header; raises ValueError on anything that is not miIO."""
    if len(data) < 32 or data[:2] != b"\x21\x31":
        raise ValueError("not a miIO packet")
    _, _, _, device_id, stamp = struct.unpack(">HHIII", data[:16])
    return device_id, stamp


class Device:
    """Same call shape as python-miio's Device: Device(ip, token, timeout).send(cmd, params, retry_count)."""

    def __init__(self, ip, token, timeout=2):
        self.ip, self.token, self.timeout = ip, bytes.fromhex(token), timeout
        self.id = random.randint(1, 9999)
        self.device_id = None  # learned by the hello handshake

    def _exchange(self, sock, packet):
        sock.sendto(packet, (self.ip, PORT))
        return sock.recvfrom(4096)[0]

    def send(self, cmd, params=None, retry_count=1):
        for attempt in range(retry_count + 1):
            try:
                return self._send(cmd, params or [])
            except (OSError, ValueError) as e:  # socket.timeout is an OSError
                self.device_id = None  # handshake again on the retry
                error = e
        raise error

    def _send(self, cmd, params):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(self.timeout)
            if self.device_id is None:
                self.device_id, self.stamp = parse_header(self._exchange(sock, HELLO))
                self.stamp_at = time.monotonic()
            # The bulb drops requests whose id it has already seen, so the id only goes up.
            self.id += 1
            body = json.dumps({"id": self.id, "method": cmd, "params": params}).encode()
            stamp = self.stamp + int(time.monotonic() - self.stamp_at) + 1
            reply = self._exchange(sock, pack(self.token, self.device_id, stamp, encrypt(self.token, body)))
        parse_header(reply)
        if hashlib.md5(reply[:16] + self.token + reply[32:]).digest() != reply[16:32]:
            raise ValueError("bad checksum in reply")
        answer = json.loads(decrypt(self.token, reply[32:]).rstrip(b"\0"))
        if "error" in answer:
            raise RuntimeError(f"bulb error: {answer['error']}")
        return answer["result"]
