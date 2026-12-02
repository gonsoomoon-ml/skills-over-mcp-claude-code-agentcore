"""테스트가 app/ 의 모듈(search · ledger)을 Runtime 에서와 같은 이름으로 불러오게 한다."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "app"))
