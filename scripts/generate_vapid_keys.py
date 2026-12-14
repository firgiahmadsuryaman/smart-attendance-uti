"""Generate a VAPID key pair for Web Push. Prints keys; does not edit .env."""
import base64

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def main() -> None:
    key = ec.generate_private_key(ec.SECP256R1())
    private_value = key.private_numbers().private_value.to_bytes(32, "big")
    public_value = key.public_key().public_bytes(
        encoding=serialization.Encoding.X962,
        format=serialization.PublicFormat.UncompressedPoint,
    )
    print("Tambahkan tiga nilai berikut ke .env, lalu simpan file dengan aman:")
    print("VAPID_PUBLIC_KEY=" + b64url(public_value))
    print("VAPID_PRIVATE_KEY=" + b64url(private_value))
    print("VAPID_CLAIMS_EMAIL=mailto:alamat-admin-kampus@example.com")
    print("Jangan bagikan VAPID_PRIVATE_KEY atau commit ke GitHub.")


if __name__ == "__main__":
    main()
