"""Check that StockProof's maintained project references and fixtures exist."""

import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REQUIRED = (
    "AGENTS.md", "README.md", "requirements-stockproof.txt", "vault/00_PRD.md",
    "vault/01_CONTEXT.md", "vault/02_TASKS.md", "vault/03_HANDOFF.md", "vault/04_ARCHITECTURE.md", "vault/05_CONTRACTS.md",
    "vault/STOCKPROOF_STARTUP.md", "stockproof/__main__.py", "stockproof/store.py", "stockproof/redact.py",
    "tests/test_stockproof_vault.py",
    "tests/test_stockproof_ledger.py", "tests/test_stockproof_eval.py", "tests/test_stockproof_surveyor.py",
    "tests/test_stockproof_stress.py", "scripts/eval_stockproof.py", "tests/eval_set/manifest.json",
    "stockproof/web/index.html", "stockproof/web/dashboard.js", "stockproof/web/surveyor.html",
    "stockproof/web/surveyor.js",
    "stockproof/fixtures/catalog.csv", "stockproof/fixtures/opening-count.csv",
    "stockproof/fixtures/supplier-invoice.pdf", "stockproof/fixtures/sales-register.csv",
    "stockproof/fixtures/supplier-return.png", "submission/stockproof-pitch.html",
    "submission/stockproof-case-study.md", "tests/test_stockproof.py", "scripts/verify_stockproof_browser.py",
)
TYPOGRAPHY = re.compile(r"[\u2014\u2600-\u27ff\U0001f300-\U0001faff]")
LINK = re.compile(r"\[[^]]+]\(([^)]+)\)")


def check():
    problems = [f"Missing or empty: {name}" for name in REQUIRED
                if not (ROOT / name).is_file() or not (ROOT / name).stat().st_size]
    documents = [*ROOT.glob("vault/*.md"), *ROOT.glob("submission/stockproof-*")]
    code = [path for path in (ROOT / "stockproof").rglob("*") if path.suffix in {".py", ".js", ".html", ".css"}]
    for path in [*documents, *code]:
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if TYPOGRAPHY.search(line):
                problems.append(f"StockProof typography: {path.relative_to(ROOT)}:{number}")
    for doc in [*ROOT.glob("vault/*.md"), ROOT / "README.md"]:
        for target in LINK.findall(doc.read_text(encoding="utf-8")):
            value = target.split("#", 1)[0]
            if value and not value.startswith(("http://", "https://")) and not (doc.parent / value).exists():
                problems.append(f"Missing local link in {doc.relative_to(ROOT)}: {value}")
    handoff = ROOT / "vault/03_HANDOFF.md"
    if handoff.is_file() and len(handoff.read_text(encoding="utf-8")) > 4500:
        problems.append("Handoff exceeds the conservative 4,500-character limit.")
    return problems


def main():
    problems = check()
    if problems:
        print("\n".join(problems))
        raise SystemExit(1)
    print("StockProof files, links, typography and handoff size passed.")


if __name__ == "__main__":
    main()
