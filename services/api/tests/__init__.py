import sys
from pathlib import Path

# Asegurar que backend/ esté en sys.path para los tests.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
