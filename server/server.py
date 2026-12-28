#!/usr/bin/env python3
"""MiddlewareHandler relay (runs on the VPS, behind Nginx). Needs MongoDB and pymongo."""
import asyncio

from app.application import main

asyncio.run(main())
