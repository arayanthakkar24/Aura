"""Managed sidecar entry point launched by the Aura Tauri Rust host.

Reads two newline-delimited secrets strictly from the anonymous stdin pipe:
  1. Ephemeral session bearer token (>= 32 chars)
  2. SQLCipher 256-bit database key (exactly 64 lowercase hex chars)

Never reads secrets from CLI arguments, environment variables, or files,
and never silently falls back to unencrypted SQLite.
"""

from __future__ import annotations

import argparse
import sys

import uvicorn

from app.core.auth import is_valid_server_token
from app.core.config import AuraSettings
from app.db.repository import SQLiteConversationRepository
from app.db.schema import validate_db_key_hex
from app.main import create_app
from app.providers.router import resolve_provider


def main() -> int:
    parser = argparse.ArgumentParser(description="Aura loopback backend server")
    parser.add_argument("--host", default="127.0.0.1", choices=("127.0.0.1", "::1"))
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()

    if not (1024 <= args.port <= 65535):
        print("Invalid loopback port.", file=sys.stderr)
        return 2

    session_token = sys.stdin.readline().strip()
    db_key_hex = sys.stdin.readline().strip()

    if not is_valid_server_token(session_token):
        print("Missing or invalid session token on stdin.", file=sys.stderr)
        return 3

    try:
        validate_db_key_hex(db_key_hex)
    except ValueError:
        print("Missing or invalid database encryption key on stdin.", file=sys.stderr)
        return 4

    settings = AuraSettings(host=args.host, port=args.port)
    db_path = settings.data_dir / settings.sqlite_filename
    try:
        repository = SQLiteConversationRepository(db_path, db_key_hex=db_key_hex)
    except (RuntimeError, ValueError, OSError):
        print("Failed to open or verify encrypted SQLCipher database.", file=sys.stderr)
        return 5
    finally:
        # Clear local reference as early as practical.
        db_key_hex = ""

    provider = resolve_provider(settings)
    app = create_app(
        session_token=session_token,
        settings=settings,
        provider=provider,
        repository=repository,
    )

    try:
        uvicorn.run(
            app,
            host=args.host,
            port=args.port,
            log_level="warning",
            access_log=False,
            server_header=False,
        )
    finally:
        app.state.wake_word.disable()
        app.state.tts_manager.shutdown()
        app.state.stt_pipeline.shutdown()
        repository.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
