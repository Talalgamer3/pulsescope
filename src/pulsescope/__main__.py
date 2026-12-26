"""Allow running PulseScope directly via `python -m pulsescope` (Smart App Control safe)."""

from pulsescope.cli import app

if __name__ == "__main__":
    app()
