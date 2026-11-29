"""Locate and verify the external firmware volume used by host-only tests."""
import hashlib
import os
from pathlib import Path

BYTES = 1267948
SHA256 = '3d5dbd6ff28093e38a16c02af813fe7d2624d8e9b83ff407045e467e86904f5a'


def firmware_volume():
    """Return the verified fixture, or None if no optional fixture is present."""
    override = os.environ.get('GTA4L_FIRMWARE_FIXTURE')
    path = (Path(override).expanduser() if override else
            Path(__file__).resolve().parents[1] / '.cache/firmware/SILICIUM_UEFI.fd')
    if override is None and not path.exists():
        return None
    if not path.is_file() or path.stat().st_size != BYTES:
        raise SystemExit('firmware fixture missing or wrong size (set GTA4L_FIRMWARE_FIXTURE)')
    if hashlib.sha256(path.read_bytes()).hexdigest() != SHA256:
        raise SystemExit('firmware fixture SHA-256 mismatch')
    return path
