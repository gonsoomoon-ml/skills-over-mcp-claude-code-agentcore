"""서버 코드와 라이브러리를 Runtime 용 zip 하나로 묶는다(AWS 호출 없음).

Runtime 은 arm64 리눅스에서 돈다 → 라이브러리를 그 플랫폼용으로 받아야 한다(이 PC 는 x86 이라 그대로 못 쓴다).
zip 안의 모양: main.py(= app/server.py) · search.py · ledger.py · skills/ · 라이브러리 폴더들 — 모두 맨 위에 둔다.
"""
import shutil
import subprocess
import zipfile
from pathlib import Path

ROOT = Path(__file__).parent.parent
PKG = ROOT / "build" / "deployment_package"
ZIP = ROOT / "build" / "deployment_package.zip"
REQUIREMENTS = ["fastmcp==4.2.6", "boto3==1.44.15"]  # 버전을 고정한다 — 다시 빌드해도 같은 것이 나오게

shutil.rmtree(PKG.parent, ignore_errors=True)
PKG.mkdir(parents=True)

# ① 라이브러리 — arm64 용으로 미리 빌드된 파일(wheel)만 받는다
subprocess.run(
    ["uv", "pip", "install", "--quiet", "--python-platform", "aarch64-manylinux2014", "--python-version", "3.12",
     "--only-binary=:all:", "--target", str(PKG), *REQUIREMENTS],
    check=True,
)

# ② 우리 코드 — Runtime 은 main.py 를 실행한다
shutil.copy(ROOT / "app" / "server.py", PKG / "main.py")
for module in ("search.py", "ledger.py"):
    shutil.copy(ROOT / "app" / module, PKG / module)
shutil.copytree(ROOT / "app" / "skills", PKG / "skills")

# ③ zip — 파일 권한을 그대로 담는다(ZipInfo.from_file 이 권한을 읽어 온다)
with zipfile.ZipFile(ZIP, "w", zipfile.ZIP_DEFLATED) as z:
    for p in sorted(PKG.rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts:
            info = zipfile.ZipInfo.from_file(p, p.relative_to(PKG).as_posix())
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, p.read_bytes())

names = set(zipfile.ZipFile(ZIP).namelist())
print(f"built {ZIP.name}: {ZIP.stat().st_size / 1e6:.1f} MB, {len(names)} files")
missing = {"main.py", "search.py", "ledger.py", "skills/article-search/SKILL.md", "boto3/__init__.py"} - names
print("required files at top:", "ok" if not missing else f"MISSING {sorted(missing)}")
if missing:
    raise SystemExit(1)
