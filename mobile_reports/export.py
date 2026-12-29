"""Build a clean, standalone report project. Never copy the working tree or Git history."""
from pathlib import Path
import shutil
import tempfile

ROOT = Path(__file__).resolve().parents[1]
FILES = (
    "lab/__init__.py", "lab/bars.py", "lab/features.py", "lab/swing.py",
    "lab/news_picker.py", "lab/news_selection.py", "lab/news_sentiment.py",
    "lab/news_outcomes.py", "lab/mobile_report.py",
    "sm/__init__.py", "sm/market.py", "sm/data_control.py",
    "sx/__init__.py", "sx/market.py",
    "tests/test_news_picker.py", "tests/test_mobile_report.py",
)


def export():
    destination = Path(tempfile.mkdtemp(prefix="market-lab-reports-"))
    sources = {name: name for name in FILES}
    sources.update({
        "mobile_reports/report.yml": ".github/workflows/report.yml",
        "mobile_reports/requirements.txt": "requirements.txt",
        "mobile_reports/guide.md": "GUIDE.md",
    })
    for source, relative in sources.items():
        path = ROOT / source
        if path.resolve() != path or not path.is_file():
            raise ValueError(f"Expected a regular project file at {source}")
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
    (destination / ".gitignore").write_text(
        "/data/\n/.venv/\n/web/\n__pycache__/\n*.pyc\n*.env\nsettings.json\nsecrets.json\n")
    (destination / "README.md").write_text(
        "# Market Lab\n\nWaiting for the first verified report. [How it works](GUIDE.md)\n")
    return destination


if __name__ == "__main__":
    print(export())
