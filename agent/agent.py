#!/usr/bin/env python3
"""MiddlewareHandler agent (runs on the laptop). Control panel: http://localhost:7070  Standard library only."""
import asyncio

from app.application import main

asyncio.run(main())
