"""
Cadena de hashes de la bitácora de auditoría (HU19).

Cada registro guarda el hash SHA-256 de su contenido más el hash del registro
anterior. Alterar, borrar o intercalar un registro rompe la cadena desde ese
punto, y `manage.py verificar_bitacora` lo detecta. La base, además, rechaza
UPDATE y DELETE sobre la tabla con un trigger.
"""

from __future__ import annotations

import hashlib
import json

GENESIS = "0" * 64
# Clave del bloqueo consultivo de Postgres que serializa las inserciones.
ADVISORY_LOCK_ID = 7_301_917


def compute_hash(entry, previous_hash: str) -> str:
    """`entry` es un AuditLog (o su versión histórica en una migración)."""
    payload = {
        "user": entry.user_id,
        "action": entry.action,
        "entity": entry.entity,
        "entity_id": entry.entity_id,
        "ip": entry.ip_address,
        "metadata": entry.metadata,
        "created_at": entry.created_at.isoformat(),
    }
    content = json.dumps(
        payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str
    )
    return hashlib.sha256(f"{previous_hash}|{content}".encode()).hexdigest()


def verify(entries) -> int | None:
    """Recorre la bitácora en orden y devuelve el id del primer registro roto, o None."""
    previous = GENESIS
    for entry in entries:
        if entry.previous_hash != previous or entry.hash != compute_hash(entry, previous):
            return entry.pk
        previous = entry.hash
    return None
