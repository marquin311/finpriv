"""Generate VAPID keys for Web Push Notifications + random secrets for Render/Cloud deploy."""
import base64
import secrets

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def main() -> None:
    private_key = ec.generate_private_key(ec.SECP256R1())
    priv_raw = private_key.private_numbers().private_value.to_bytes(32, byteorder="big")
    pub_raw = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.X962,
        format=serialization.PublicFormat.UncompressedPoint,
    )

    print("# Cole estas variaveis no seu .env local e no painel do Render:")
    print(f"VAPID_PUBLIC_KEY={_b64url(pub_raw)}")
    print(f"VAPID_PRIVATE_KEY={_b64url(priv_raw)}")
    print("VAPID_SUBJECT=mailto:seu-email@exemplo.com")
    print(f"CRON_SECRET={secrets.token_urlsafe(32)}")
    print(f"SECRET_KEY={secrets.token_urlsafe(48)}")


if __name__ == "__main__":
    main()
