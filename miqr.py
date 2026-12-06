"""Mi account QR-code login and device list (scan with the Mi Home app; no password, no e-mail confirmation).

Ported from Xiaomi-cloud-tokens-extractor by Piotr Machowski (MIT licence):
https://github.com/PiotrMachowski/Xiaomi-cloud-tokens-extractor
"""
import base64
import hashlib
import json
import os
import random
import time

import requests
from cryptography.hazmat.decrepit.ciphers.algorithms import ARC4
from cryptography.hazmat.primitives.ciphers import Cipher

SERVERS = ["cn", "de", "us", "ru", "tw", "sg", "in", "i2"]


def _json(text):
    return json.loads(text.replace("&&&START&&&", ""))


def _rc4(key_b64, data):
    # Xiaomi's RC4 variant drops the first 1024 keystream bytes.
    enc = Cipher(ARC4(base64.b64decode(key_b64)), mode=None).encryptor()
    enc.update(bytes(1024))
    return enc.update(data)


def _enc_signature(url, signed_nonce, params):
    parts = ["POST", url.split("com")[1].replace("/app/", "/"), *(f"{k}={v}" for k, v in params.items()), signed_nonce]
    return base64.b64encode(hashlib.sha1("&".join(parts).encode()).digest()).decode()


class QrLogin:
    def __init__(self):
        self.session = requests.session()
        letters = "".join(chr(random.randint(97, 122)) for _ in range(18))
        self.agent = f"{letters}-{''.join(chr(random.randint(65, 69)) for _ in range(13))} APP/com.xiaomi.mihome APPV/10.5.201"

    def start(self):
        """Returns the QR code as PNG bytes."""
        r = self.session.get("https://account.xiaomi.com/longPolling/loginUrl", timeout=15, params={
            "_qrsize": "240", "qs": "%3Fsid%3Dxiaomiio%26_json%3Dtrue", "callback": "https://sts.api.io.mi.com/sts",
            "_hasLogo": "false", "sid": "xiaomiio", "serviceParam": "", "_locale": "en_GB",
            "_dc": str(int(time.time() * 1000))})
        r.raise_for_status()
        data = _json(r.text)
        self.poll_url, self.timeout, self.login_url = data["lp"], data["timeout"], data["loginUrl"]
        img = self.session.get(data["qr"], timeout=15)
        img.raise_for_status()
        return img.content

    def wait(self):
        """Blocks until the QR is scanned and confirmed in Mi Home; raises on timeout."""
        deadline = time.time() + self.timeout
        while time.time() < deadline:
            try:
                r = self.session.get(self.poll_url, timeout=10)
            except requests.exceptions.Timeout:
                continue
            if r.status_code == 200:
                data = _json(r.text)
                self.user_id, self.ssecurity = data["userId"], data["ssecurity"]
                loc = self.session.get(data["location"], timeout=15)
                loc.raise_for_status()
                self.service_token = loc.cookies["serviceToken"]
                return
        raise TimeoutError("QR code expired, try again.")

    def _call(self, server, path, data):
        url = ("https://" if server == "cn" else f"https://{server}.") + "api.io.mi.com/app" + path
        nonce = base64.b64encode(os.urandom(8) + int(time.time() / 60).to_bytes(4, "big")).decode()
        signed_nonce = base64.b64encode(hashlib.sha256(base64.b64decode(self.ssecurity) + base64.b64decode(nonce)).digest()).decode()
        params = {"data": json.dumps(data)}
        params["rc4_hash__"] = _enc_signature(url, signed_nonce, params)
        params = {k: base64.b64encode(_rc4(signed_nonce, v.encode())).decode() for k, v in params.items()}
        params.update(signature=_enc_signature(url, signed_nonce, params), ssecurity=self.ssecurity, _nonce=nonce)
        r = self.session.post(url, params=params, timeout=15, headers={
            "Accept-Encoding": "identity", "User-Agent": self.agent, "Content-Type": "application/x-www-form-urlencoded",
            "x-xiaomi-protocal-flag-cli": "PROTOCAL-HTTP2", "MIOT-ENCRYPT-ALGORITHM": "ENCRYPT-RC4"},
            cookies={"userId": str(self.user_id), "serviceToken": self.service_token,
                     "yetAnotherServiceToken": self.service_token, "locale": "en_GB"})
        return json.loads(_rc4(signed_nonce, base64.b64decode(r.text))) if r.status_code == 200 else None

    def devices(self):
        """All devices (dicts with name, model, localip, token, did) on every server, own and shared homes."""
        found = {}
        for server in SERVERS:
            homes = [(h["id"], self.user_id) for h in ((self._call(server, "/v2/homeroom/gethome", {
                "fg": True, "fetch_share": True, "fetch_share_dev": True, "limit": 300, "app_ver": 7}) or {})
                .get("result") or {}).get("homelist") or []]
            shared = (self._call(server, "/v2/user/get_device_cnt", {"fetch_own": True, "fetch_share": True}) or {})
            homes += [(h["home_id"], h["home_owner"]) for h in ((shared.get("result") or {}).get("share") or {}).get("share_family") or []]
            for home_id, owner in homes:
                resp = self._call(server, "/v2/home/home_device_list", {
                    "home_owner": int(owner), "home_id": int(home_id), "limit": 200,
                    "get_split_device": True, "support_smart_home": True}) or {}
                for d in (resp.get("result") or {}).get("device_info") or []:
                    found.setdefault(d["did"], d)
        return list(found.values())


if __name__ == "__main__":
    # Self-check against known RC4 output: decrypt(encrypt(x)) == x and the 1024-byte drop is applied.
    key = base64.b64encode(b"k" * 32).decode()
    assert _rc4(key, _rc4(key, b"hello")) == b"hello"
    assert _rc4(key, b"\0" * 4) != Cipher(ARC4(b"k" * 32), mode=None).encryptor().update(b"\0" * 4)
    print("ok")
