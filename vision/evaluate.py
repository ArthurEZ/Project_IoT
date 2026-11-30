"""Quantitative + qualitative evaluation (rubric 9.1 / 9.2).

Put photos in a folder with labels.csv:   file,expected      (expected = 1 if addressed to the owner, else 0)
    python vision/evaluate.py eval/images [--no-ai]
Writes eval/out/report.md and copies photos into eval/out/success/ and eval/out/failure/.
"""
import argparse, csv, pathlib, shutil, time
import pipeline

ap = argparse.ArgumentParser()
ap.add_argument("folder", type=pathlib.Path)
ap.add_argument("--no-ai", action="store_true", help="skip Gemini (measure OCR only)")
ap.add_argument("--out", type=pathlib.Path, default=pathlib.Path("eval/out"))
args = ap.parse_args()

rows = list(csv.DictReader(open(args.folder / "labels.csv", encoding="utf-8")))
assert rows, "labels.csv is empty"
shutil.rmtree(args.out, ignore_errors=True)
for d in ("success", "failure"):
    (args.out / d).mkdir(parents=True)

pipeline.reader()  # model load time is not part of per-image latency
results, start = [], time.perf_counter()
for row in rows:
    jpeg = (args.folder / row["file"]).read_bytes()
    r = pipeline.analyse(jpeg, use_ai=not args.no_ai)
    r.update(file=row["file"], expected=int(row["expected"]), ok=r["match"] == int(row["expected"]))
    shutil.copy(args.folder / row["file"], args.out / ("success" if r["ok"] else "failure") / row["file"])
    results.append(r)
    print(("OK  " if r["ok"] else "FAIL"), row["file"], r["ocr_text"][:60])
total_s = time.perf_counter() - start

n = len(results)
tp = sum(r["match"] and r["expected"] for r in results)
fp = sum(r["match"] and not r["expected"] for r in results)
fn = sum(not r["match"] and r["expected"] for r in results)
acc = sum(r["ok"] for r in results) / n
prec = tp / (tp + fp) if tp + fp else 0
rec = tp / (tp + fn) if tp + fn else 0
ocr_ms = sum(r["ocr_ms"] for r in results) / n
ai_ms = sum(r["ai_ms"] for r in results) / n

lines = [
    "# Vision evaluation", "",
    f"Test images: {n} ({sum(r['expected'] for r in results)} addressed to owner, {n - sum(r['expected'] for r in results)} not)", "",
    "| Metric | Value |", "|---|---|",
    f"| Accuracy | {acc:.1%} |", f"| Precision | {prec:.1%} |", f"| Recall | {rec:.1%} |",
    f"| Mean OCR latency | {ocr_ms:.0f} ms |", f"| Mean Gemini latency | {ai_ms:.0f} ms |",
    f"| Throughput (whole pipeline) | {n / total_s:.2f} fps |", "",
    "## Cases", "", "| Result | File | Expected | Predicted | OCR text | Caption |", "|---|---|---|---|---|---|",
]
for r in sorted(results, key=lambda r: r["ok"]):
    cell = lambda s: s.replace("|", "/").replace("\n", " ")[:80]
    lines.append(f"| {'✅' if r['ok'] else '❌'} | {r['file']} | {r['expected']} | {r['match']} | {cell(r['ocr_text'])} | {cell(r['caption'])} |")
(args.out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
print(f"\naccuracy {acc:.1%}  precision {prec:.1%}  recall {rec:.1%}  {n / total_s:.2f} fps  -> {args.out / 'report.md'}")
