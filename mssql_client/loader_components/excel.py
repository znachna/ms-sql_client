import hashlib
from pathlib import Path

import pandas as pd


def read_excel_file(file_path: Path) -> pd.DataFrame:
    return pd.read_excel(file_path)


def safe_md5(file_path: Path) -> str | None:
    try:
        digest = hashlib.md5()
        with file_path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(8192), b""):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return None
