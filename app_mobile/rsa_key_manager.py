
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa


BASE_DIR = Path(__file__).resolve().parent
KEY_DIR = BASE_DIR / "server_keys"

PRIVATE_KEY_PATH = KEY_DIR / "private_key.pem"
PUBLIC_KEY_PATH = KEY_DIR / "public_key.pem"


def load_or_generate_keys():
    KEY_DIR.mkdir(parents=True, exist_ok=True)

    if PRIVATE_KEY_PATH.exists():
        with open(PRIVATE_KEY_PATH, "rb") as key_file:
            private_key = serialization.load_pem_private_key(
                key_file.read(),
                password=None,
            )
    else:
        private_key = rsa.generate_private_key(
            public_exponent=65537,
            key_size=2048,
        )

        private_pem = private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )

        with open(PRIVATE_KEY_PATH, "wb") as key_file:
            key_file.write(private_pem)

        try:
            PRIVATE_KEY_PATH.chmod(0o600)
        except OSError:
            pass

    public_key = private_key.public_key()

    public_pem = public_key.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )

    PUBLIC_KEY_PATH.write_bytes(public_pem)

    return private_key, public_key


def get_public_key_parameters():
    _, public_key = load_or_generate_keys()

    numbers = public_key.public_numbers()

    return {
        "algorithm": "RSA-OAEP-SHA256",
        "key_size": public_key.key_size,
        "n": format(numbers.n, "x"),
        "e": format(numbers.e, "x"),
    }
