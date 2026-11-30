from __future__ import annotations

import json
from pathlib import Path

from imgopt.adapters.inbound.http.app import create_app
from imgopt.config import Settings

ROOT = Path(__file__).resolve().parents[3]
OUTPUT = ROOT / "packages" / "contracts" / "openapi.json"


def main() -> None:
    settings = Settings(
        _env_file=None,
        app_profile="local",
        public_base_url="https://img.example.com",
        openapi_docs=True,
        cloudfront_domain="img.example.com",
        local_storage_dir=Path(".local/storage"),
    )
    schema = create_app(settings).openapi()
    OUTPUT.write_text(
        json.dumps(schema, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {OUTPUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
