"""CrowdTrip AI — Main Launcher."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from aiohttp import web
from server import config
from server.app import create_app


def main() -> None:
    app = create_app()
    print(f"============================================================")
    print(f"  CrowdTrip AI — Travel Together. Save Together.")
    print(f"  Running on: http://{config.HOST}:{config.PORT}")
    print(f"  AI Engine : {'Live Gemini (' + config.GEMINI_MODEL + ')' if config.GEMINI_API_KEY else 'Demo AI Mode (set GEMINI_API_KEY for live)'}")
    print(f"  Map Engine: {'Mapbox GL' if config.MAPBOX_TOKEN else ('MapTiler' if config.MAPTILER_KEY else 'Interactive 3D Fallback + MapLibre')}")
    print(f"  Demo Login: arjun@crowdtrip.demo / CrowdTrip2027")
    print(f"============================================================")
    web.run_app(app, host=config.HOST, port=config.PORT, print=None)


if __name__ == "__main__":
    main()
