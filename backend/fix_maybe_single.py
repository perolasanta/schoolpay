"""
Fix all .maybe_single() usage in postgrest-py across SchoolPay backend.
Run from anywhere:  python fix_maybe_single_final.py /path/to/your/app
"""
import re, sys
from pathlib import Path

def fix_file(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines(keepends=True)
    new_lines = list(lines)
    report = []

    i = 0
    while i < len(new_lines):
        line = new_lines[i]

        # ── Case 1: .limit(1).execute() on ONE line ──────────────
        if ".limit(1).execute()" in line:
            new_lines[i] = line.replace(".limit(1).execute()", ".limit(1).execute()")
            report.append(f"L{i+1} [inline] {line.strip()[:80]}")

            # find the assigned variable name on this same line
            m = re.match(r"\s*(\w+)\s*=", line)
            if m:
                _patch_data_access(new_lines, var=m.group(1), after_line=i+1, report=report)
            i += 1
            continue

        # ── Case 2: .maybe_single() at end of line (chained multiline) ─
        stripped = line.rstrip()
        if re.search(r"\.maybe_single\(\)\s*$", stripped):
            new_lines[i] = re.sub(r"\.maybe_single\(\)", ".limit(1)", line)
            report.append(f"L{i+1} [multiline] {line.strip()[:80]}")

            # locate the .execute() call (within next 4 lines)
            exec_line_idx = None
            for j in range(i + 1, min(i + 5, len(new_lines))):
                if ".execute()" in new_lines[j]:
                    exec_line_idx = j
                    break

            # find the variable assignment — look backward from i
            var = None
            for k in range(i, max(i - 12, -1), -1):
                m = re.match(r"\s*(\w+)\s*=", new_lines[k])
                if m:
                    var = m.group(1)
                    break

            if var and exec_line_idx is not None:
                _patch_data_access(new_lines, var=var, after_line=exec_line_idx + 1, report=report)
            i += 1
            continue

        i += 1

    new_text = "".join(new_lines)
    if new_text != text:
        path.write_text(new_text, encoding="utf-8")
    return report


def _patch_data_access(lines: list[str], var: str, after_line: int, report: list[str]):
    """
    After the query, find lines that use var.data and patch them.
    Skips:
      - `if not var.data` / `if var.data` (boolean checks — don't index)
      - `var.data or []`                  (boolean default — don't index)
      - `var.data[0]`                     (already fixed)
      - `for x in var.data`               (iteration — don't index)
    """
    pattern = re.compile(r"\b" + re.escape(var) + r"\.data\b")
    skip_pattern = re.compile(
        r"(if\s+(not\s+)?" + re.escape(var) + r"\.data"
        r"|" + re.escape(var) + r"\.data\s*(or|and)"
        r"|for\s+\w+\s+in\s+" + re.escape(var) + r"\.data"
        r"|" + re.escape(var) + r"\.data\[0\]"
        r")"
    )
    for m_idx in range(after_line, min(after_line + 10, len(lines))):
        mline = lines[m_idx]
        if not pattern.search(mline):
            continue
        if skip_pattern.search(mline):
            continue
        fixed = pattern.sub(var + ".data[0]", mline)
        if fixed != mline:
            lines[m_idx] = fixed
            report.append(f"  └─ L{m_idx+1} .data → .data[0]: {mline.strip()[:70]}")


def main():
    if len(sys.argv) < 2:
        print("Usage: python fix_maybe_single_final.py /path/to/app")
        sys.exit(1)

    target = Path(sys.argv[1])
    if not target.exists():
        print(f"Path not found: {target}")
        sys.exit(1)

    total = 0
    for path in sorted(target.rglob("*.py")):
        if "__pycache__" in str(path):
            continue
        changes = fix_file(path)
        if changes:
            rel = path.relative_to(target)
            print(f"\n── {rel} ({len(changes)} changes) ──")
            for c in changes:
                print(f"  {c}")
            total += len(changes)

    print(f"\n{'='*60}")
    print(f"Done. {total} total changes across codebase.")

if __name__ == "__main__":
    main()
