"""Стан бота (підписники, що вже надіслано) — зашифрований файл у гілці data.

Репозиторій публічний, тож Telegram ID підписників у відкритому вигляді
лежати там не можуть. Шифруємо ключем, похідним від токена бота (він лише в
GitHub Secrets). Без сторонніх бібліотек: потік ключа — HMAC-SHA256 у режимі
лічильника, цілісність — HMAC-SHA256 (encrypt-then-MAC).

Адрес не зберігаємо зовсім: лише номер черги.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
from pathlib import Path

EMPTY = {"offset": 0, "subs": {}}


def _keys(secret: str) -> tuple[bytes, bytes]:
    root = hashlib.sha256(b"kpo-bot-state:" + secret.encode()).digest()
    return hmac.new(root, b"enc", "sha256").digest(), hmac.new(root, b"mac", "sha256").digest()


def _stream(key: bytes, nonce: bytes, n: int) -> bytes:
    out, i = bytearray(), 0
    while len(out) < n:
        out += hmac.new(key, nonce + i.to_bytes(8, "big"), "sha256").digest()
        i += 1
    return bytes(out[:n])


def encrypt(data: dict, secret: str) -> bytes:
    ek, mk = _keys(secret)
    pt = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
    nonce = os.urandom(16)
    ct = bytes(a ^ b for a, b in zip(pt, _stream(ek, nonce, len(pt))))
    tag = hmac.new(mk, nonce + ct, "sha256").digest()
    return base64.b64encode(nonce + tag + ct)


def decrypt(blob: bytes, secret: str) -> dict:
    ek, mk = _keys(secret)
    raw = base64.b64decode(blob)
    nonce, tag, ct = raw[:16], raw[16:48], raw[48:]
    if not hmac.compare_digest(tag, hmac.new(mk, nonce + ct, "sha256").digest()):
        raise ValueError("стан бота пошкоджено або змінився токен")
    return json.loads(bytes(a ^ b for a, b in zip(ct, _stream(ek, nonce, len(ct)))))


def load(path: Path, secret: str) -> dict:
    if not path.exists():
        return json.loads(json.dumps(EMPTY))
    return decrypt(path.read_bytes(), secret)


def save(path: Path, data: dict, secret: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(encrypt(data, secret))
