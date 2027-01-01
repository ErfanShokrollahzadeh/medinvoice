"""Create local-only random credentials. Existing files are never overwritten."""
import os
from pathlib import Path
import secrets
import sys

root = Path(__file__).resolve().parents[1]
target = Path(sys.argv[1]) if len(sys.argv) > 1 else root / ".env"
if target.exists():
    print("Existing configuration retained.")
else:
    template = (root / ".env.example").read_text()
    with os.fdopen(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as output:
        output.write(template.replace("DJANGO_SECRET_KEY=\n", f"DJANGO_SECRET_KEY={secrets.token_hex(40)}\n")
                     .replace("POSTGRES_PASSWORD=\n", f"POSTGRES_PASSWORD={secrets.token_hex(24)}\n"))
