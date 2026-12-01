#!/usr/bin/env python3
"""WebSocket server entrypoint for the PhysVerify-PLE agent harness."""

from __future__ import annotations

import harness
import taskbridge

if __name__ == "__main__":
  taskbridge.run(harness.solve)
