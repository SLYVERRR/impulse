#!/usr/bin/env python3
"""Apply SLYVERRR custom patches cleanly onto an upstream tweak-for-me/impulse checkout.

Fails loudly if any expected patch anchor is missing so a locked binary is never shipped.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

FORK_FEED = "https://api.github.com/repos/SLYVERRR/impulse/releases?per_page=30"


def fail(msg: str) -> None:
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(1)


def patch_unlock_wine_launch(root: Path) -> None:
    run_mod = root / "crates/shell/src/run/mod.rs"
    run_resume = root / "crates/shell/src/run/resume.rs"
    if not run_mod.is_file() or not run_resume.is_file():
        fail(f"Missing run module files in {root}")

    # 1. crates/shell/src/run/mod.rs
    mod_src = run_mod.read_text(encoding="utf-8")

    # Remove `hosted: Option<GameId>,` and its doc comment from `pub struct Runs`
    mod_new, n_field = re.subn(
        r"(?:\r?\n[ \t]*///[^\r\n]*)*\r?\n[ \t]*hosted:\s*Option<GameId>,",
        "",
        mod_src,
        count=1,
    )
    if n_field != 1:
        fail("Could not find `hosted: Option<GameId>,` in crates/shell/src/run/mod.rs")

    if re.search(r"///[^\r\n]*\r?\n[ \t]*\}", mod_new):
        fail("Dangling doc comment left before closing brace in crates/shell/src/run/mod.rs")

    # Remove `, hosted: None` from `Runs::new`
    mod_new, n_init = re.subn(
        r",\s*hosted:\s*None\b",
        "",
        mod_new,
        count=1,
    )
    if n_init != 1:
        fail("Could not find `hosted: None` initializer in crates/shell/src/run/mod.rs")

    # Remove Wine restriction in `Runs::can_start`
    mod_new, n_guard = re.subn(
        r"\n[ \t]*&&\s*\(!client::wine\(\)\s*\|\|\s*self\.hosted\.as_ref\(\)\s*==\s*Some\(&game\.id\)\)",
        "",
        mod_new,
        count=1,
    )
    if n_guard != 1:
        fail("Could not find Wine lock in `Runs::can_start` (crates/shell/src/run/mod.rs)")

    # Clean up doc comment mentioning `; under Wine only the hosted game` (non-fatal if reworded)
    mod_new = re.sub(
        r";\s*under Wine only the hosted game",
        "",
        mod_new,
    )

    run_mod.write_text(mod_new, encoding="utf-8")

    # 2. crates/shell/src/run/resume.rs
    resume_src = run_resume.read_text(encoding="utf-8")
    resume_new, n_resume = re.subn(
        r"\n[ \t]*if\s+matches!\(resume\.game,\s*Pending::Exe\(_\)\)\s*\{\s*\n[ \t]*self\.hosted\s*=\s*Some\(game\.clone\(\)\);\s*\n[ \t]*\}",
        "",
        resume_src,
        count=1,
    )
    if n_resume != 1:
        fail("Could not find `self.hosted = Some(game.clone());` block in crates/shell/src/run/resume.rs")

    run_resume.write_text(resume_new, encoding="utf-8")

    # Strict verification
    can_start_m = re.search(r"pub fn can_start\b.*?\n[ \t]*\}", mod_new, flags=re.DOTALL)
    if not can_start_m:
        fail("Could not re-locate `pub fn can_start` for verification")
    if "client::wine()" in can_start_m.group(0) or "self.hosted" in can_start_m.group(0):
        fail("`can_start` still contains Wine or hosted restriction after patching")

    for rs_file in (root / "crates/shell/src/run").rglob("*.rs"):
        if "self.hosted" in rs_file.read_text(encoding="utf-8"):
            fail(f"Found leftover `self.hosted` reference in {rs_file}")

    print("[OK] Patch 1: Unlocked LAUNCH + ATTACH under Wine/Proton")


def patch_update_feed(root: Path) -> None:
    links_rs = root / "crates/shell/src/about/links.rs"
    if not links_rs.is_file():
        fail(f"Missing {links_rs}")

    src = links_rs.read_text(encoding="utf-8")
    new, n_feed = re.subn(
        r'^pub const FEED: &str = .*?;',
        f'pub const FEED: &str = "{FORK_FEED}";',
        src,
        count=1,
        flags=re.MULTILINE,
    )
    if n_feed != 1:
        fail("Could not find `pub const FEED: &str = ...;` in crates/shell/src/about/links.rs")
    if FORK_FEED not in new:
        fail("Fork feed URL verification failed in crates/shell/src/about/links.rs")

    links_rs.write_text(new, encoding="utf-8")
    print(f"[OK] Patch 2: Set updater FEED to {FORK_FEED}")


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: apply_custom_patches.py <impulse-source-dir>", file=sys.stderr)
        return 2
    root = Path(sys.argv[1]).resolve()
    patch_unlock_wine_launch(root)
    patch_update_feed(root)

    if (root / ".git").exists():
        print("\n=== Applied git diff ===")
        subprocess.run(["git", "-C", str(root), "diff"], check=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
