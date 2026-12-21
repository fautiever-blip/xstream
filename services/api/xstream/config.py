import os
from pathlib import Path

CATALOG_DB = Path(os.environ.get("XSTREAM_CATALOG_DB", "data/catalog.db"))
