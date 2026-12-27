"""Save a model API key in the current user's Windows Credential Manager, never in the project."""

import getpass
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from spur.model_access import configured_endpoint


def main():
    if os.name != "nt" or not sys.stdin.isatty():
        raise SystemExit("Use an interactive Windows terminal, or configure SPUR_MODEL_API_KEY in the backend.")
    endpoint = configured_endpoint()
    print(f"Spur | {endpoint.model} | {endpoint.url}", flush=True)
    if os.getenv("SPUR_MODEL_API_KEY") is not None:
        raise SystemExit("Remove the SPUR_MODEL_API_KEY environment override first.")
    key = getpass.getpass("Service token: ")
    endpoint.save(key)
    if endpoint.key() != key:
        raise SystemExit("Unable to verify the saved credential.")
    print("Saved and verified the per-user credential.")


if __name__ == "__main__":
    main()
