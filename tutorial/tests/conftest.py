import sys
from pathlib import Path

# steps/ не является пакетом: добавляем его в sys.path для импорта шага 7.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "steps"))
