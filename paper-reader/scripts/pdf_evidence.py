"""Build a compact PDF index and render verified page regions."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re

import pymupdf

CAPTION = re.compile(
    r"^\s*((?i:fig(?:ure)?\.?|table))\s+([A-Z]?\d+(?:\.\d+)*)"
    r"(?:[.:]\s*|\s*[|–—]\s*|\s+(?=[A-Z(]))"
)
REFERENCES = re.compile(r"^(?:(?:[A-Z]|\d+)\.?\s+)?(?:references|bibliography)$", re.I)
APPENDIX = re.compile(r"^(?:appendix\b|supplementary (?:material|information)\b)", re.I)
WORD = re.compile(r"\b[a-zA-Z][a-zA-Z-]{2,}\b")
STOP = set("""the and for are was were has have had this that these those from with
into their its our can may might will would should not but there than then when
where which while how why all each both only such other using used use also
more most less over under between across about after before figure table
results shown paper approach method methods based different first second et al""".split())
EVIDENCE = {
    "data": r"dataset|benchmark|publicly available|proprietary|in.house|private|held.out|samples|episodes|subjects|patients|split",
    "training": r"\b(?:GPUs?|TPUs?|RTX|H20|A100|H100|H200|V100|MI300|epochs?|batch size|learning rate|optimizer|AdamW?|hardware|compute|training steps)\b",
    "evaluation": r"\b(?:ablation|baseline|evaluation|test set|confidence interval|standard deviation)\b",
}
PATTERNS = {key: re.compile(value, re.I) for key, value in EVIDENCE.items()}


def inspect_pdf(pdf, output):
    output.mkdir(parents=True, exist_ok=True)
    counts = Counter()
    index = {"source": str(pdf.resolve()), "pages": [], "captions": []}
    references = False
    with pymupdf.open(pdf) as document:
        for number, page in enumerate(document, 1):
            paragraphs = []
            hints = Counter()
            for x0, y0, x1, y1, raw, _, kind in page.get_text("blocks", sort=True):
                if kind != 0 or not raw.strip():
                    continue
                content = " ".join(raw.split())
                label = f"p{number}.{len(paragraphs) + 1}"
                paragraphs.append(f"[{label}] {content}")
                match = CAPTION.match(content)
                if match:
                    index["captions"].append({
                        "kind": "table" if match[1].lower() == "table" else "figure",
                        "id": match[2], "page": number, "block": label,
                        "bbox": [round(value, 1) for value in (x0, y0, x1, y1)],
                        "text": content[:220],
                    })
                for key, pattern in PATTERNS.items():
                    if pattern.search(content):
                        hints[key] += 1
                if REFERENCES.fullmatch(raw.strip().splitlines()[0].strip()):
                    references = True
                elif APPENDIX.match(content):
                    references = False
                elif not references:
                    counts.update(word for word in WORD.findall(content.lower()) if word not in STOP)
            (output / f"page-{number:04}.txt").write_text("\n\n".join(paragraphs), encoding="utf-8")
            index["pages"].append({"page": number, "blocks": len(paragraphs), **hints})
    if not any(item["blocks"] for item in index["pages"]):
        index["warning"] = "No PDF text layer. Use OCR or inspect rendered pages."
    index["terms"] = counts.most_common(40)
    (output / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{len(index['pages'])} pages, {len(index['captions'])} caption candidates. See {output / 'index.json'}.")


def render(pdf, page_number, output, box, dpi):
    with pymupdf.open(pdf) as document:
        if not 1 <= page_number <= len(document):
            raise ValueError("Page number is outside the PDF")
        if not 72 <= dpi <= 400:
            raise ValueError("DPI must be between 72 and 400")
        page = document[page_number - 1]
        # Text boxes are in unrotated PDF coordinates. Rendering clips use rotated coordinates.
        clip = pymupdf.Rect(box) * page.rotation_matrix if box else page.rect
        clip &= page.rect
        if clip.is_empty:
            raise ValueError("Crop does not intersect the page")
        output.parent.mkdir(parents=True, exist_ok=True)
        page.get_pixmap(clip=clip, dpi=dpi, alpha=False, annots=False).save(str(output))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    scan = commands.add_parser("index")
    scan.add_argument("pdf", type=Path)
    scan.add_argument("output", type=Path)
    crop = commands.add_parser("render")
    crop.add_argument("pdf", type=Path)
    crop.add_argument("page", type=int)
    crop.add_argument("output", type=Path)
    crop.add_argument("--box", type=float, nargs=4, metavar=("X0", "Y0", "X1", "Y1"))
    crop.add_argument("--dpi", type=int, default=180)
    args = parser.parse_args()
    if args.action == "index":
        inspect_pdf(args.pdf, args.output)
    else:
        render(args.pdf, args.page, args.output, args.box, args.dpi)


if __name__ == "__main__":
    main()
