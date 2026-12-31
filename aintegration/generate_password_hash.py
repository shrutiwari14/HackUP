import hashlib
import secrets
import sys


def generate(password: str) -> str:
    salt = secrets.token_hex(16)
    iterations = 600000
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode(), salt.encode(), iterations
    ).hex()
    return f"pbkdf2_sha256${iterations}${salt}${digest}"


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: .\\venv\\Scripts\\python.exe generate_password_hash.py <password>")
    print(generate(sys.argv[1]))
