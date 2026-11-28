"""Print an honest connection report for every integration.

Run on Windows CMD:
    python scripts\check_connections.py
"""

from __future__ import annotations

import asyncio
import json

from backend.services.integration_service import integration_status


async def main() -> None:
    status = await integration_status()
    print(json.dumps(status.model_dump(mode="json"), indent=2, default=str))


if __name__ == "__main__":
    asyncio.run(main())
