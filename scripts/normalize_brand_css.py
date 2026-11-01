"""One-off normaliser: snaps every CSS font-size to the RTEQ type scale, unifies font
families and maps the ~100 ad-hoc oranges onto the two brand accent tokens.

Run: python3 /app/scripts/normalize_brand_css.py
"""
import colorsys
import glob
import re

SRC = "/app/frontend/src"

SCALE = [(9, "--fs-2xs"), (10, "--fs-xs"), (12, "--fs-sm"), (14, "--fs-base"), (16, "--fs-md"),
         (18, "--fs-lg"), (20, "--fs-xl"), (25, "--fs-2xl"), (29, "--fs-3xl"), (33, "--fs-4xl"),
         (37, "--fs-5xl"), (42, "--fs-6xl"), (50, "--fs-7xl"), (58, "--fs-8xl"), (66, "--fs-9xl")]


def token(px: float) -> str:
    for limit, name in SCALE:
        if px <= limit:
            return f"var({name})"
    return "var(--fs-10xl)"


def size_sub(match: re.Match) -> str:
    return f"{match.group(1)}{token(float(match.group(2)))}"


def font_shorthand(match: re.Match) -> str:
    weight, px, rest = match.group(1) or "", float(match.group(2)), match.group(3)
    return f"font:{weight}{token(px)}{rest}"


def orange(hexcode: str) -> str:
    h = hexcode.lower()
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (1, 3, 5))
    hue, light, sat = colorsys.rgb_to_hls(r, g, b)
    hue *= 360
    if not (17 <= hue <= 36) or sat < 0.62:
        return hexcode
    if 0.45 <= light <= 0.66 and sat >= 0.75:
        return "var(--accent)"
    if 0.25 <= light < 0.45:
        return "var(--accent-ink)"
    return hexcode


def main() -> None:
    changed = 0
    for path in glob.glob(f"{SRC}/**/*.css", recursive=True):
        if path.endswith(("/index.css", "/workspace-navigation.css")):
            continue
        text = open(path, encoding="utf-8").read()
        new = text
        # fonts: remove per-file imports (single import lives in App.css) and unify families
        new = re.sub(r"@import url\('https://fonts\.googleapis\.com[^)]*\);\n?", "", new)
        new = new.replace("'Rajdhani',sans-serif", "var(--heading)")
        new = new.replace("'Chakra Petch','Noto Sans',sans-serif", "var(--heading)")
        new = new.replace("'Chakra Petch',sans-serif", "var(--heading)")
        new = new.replace("'Manrope','Noto Sans',sans-serif", "var(--font)")
        new = new.replace("font:12px Arial,sans-serif", "font:var(--fs-sm) var(--font)")
        new = new.replace("font:15px sans-serif", "font:var(--fs-md) var(--font)")
        # sizes
        new = re.sub(r"(font-size:)\s*([0-9.]+)px", size_sub, new)
        new = re.sub(r"font:(\d{3} )?([0-9.]+)px([ /])", font_shorthand, new)
        # colours (only standalone 6-digit hex, never 8-digit alpha values)
        new = re.sub(r"(--[\w-]+:)?(#[0-9a-fA-F]{6})(?![0-9a-fA-F])",
                     lambda m: m.group(0) if m.group(1) else orange(m.group(2)), new)
        new = new.replace("--ref-orange:#ff820b", "--ref-orange:var(--accent)")
        if new != text:
            open(path, "w", encoding="utf-8").write(new)
            changed += 1
    print("files changed:", changed)


if __name__ == "__main__":
    main()
