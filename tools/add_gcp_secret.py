"""Copy a Google service-account JSON key into .streamlit/secrets.toml.

The live dashboards (strategies/minervini/dashboard_live.py, create_new_position.py)
need a [gcp_service_account] section in the secrets file.

    python tools/add_gcp_secret.py ~/Downloads/my-project-123abc.json

Get the JSON key from Google Cloud Console: IAM & Admin -> Service Accounts ->
your account -> Keys -> Add key -> JSON. Share your positions sheets with the
key's client_email. Delete the downloaded JSON afterwards.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SECRETS = ROOT / ".streamlit" / "secrets.toml"
SECTION = "[gcp_service_account]"


def to_toml_section(key: dict) -> str:
    lines = [SECTION]
    for name, value in key.items():
        # JSON string escapes (\n, \", \\) are valid TOML basic-string escapes.
        lines.append(f"{name} = {json.dumps(value) if isinstance(value, str) else json.dumps(str(value))}")
    return "\n".join(lines) + "\n"


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)

    key_path = Path(sys.argv[1]).expanduser()
    key = json.loads(key_path.read_text())
    if key.get("type") != "service_account" or "private_key" not in key:
        sys.exit(f"{key_path} is not a service-account key (expected type = service_account).")

    SECRETS.parent.mkdir(exist_ok=True)
    existing = SECRETS.read_text() if SECRETS.exists() else ""
    if SECTION in existing:
        sys.exit(f"{SECRETS} already has {SECTION}. Remove that section first to replace it.")

    sep = "" if not existing or existing.endswith("\n\n") else ("\n" if existing.endswith("\n") else "\n\n")
    SECRETS.write_text(existing + sep + to_toml_section(key))
    SECRETS.chmod(0o600)
    print(f"Added {SECTION} for {key.get('client_email')} to {SECRETS}")
    print("Restart Streamlit (Ctrl+C, then run it again from the repo root).")


if __name__ == "__main__":
    main()
