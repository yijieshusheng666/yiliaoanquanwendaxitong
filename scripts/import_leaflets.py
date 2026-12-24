"""导入带 _manifest.csv 的说明书资料包，校验后追加，禁止静默覆盖既有药品。"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import DATA_DIR
from app.evidence.parser import parse_txt_chunks


def import_leaflets(source: Path, data: Path = DATA_DIR) -> dict:
    target = data / "texts"
    provenance = data / "import" / "leaflet_sources.json"
    records = json.loads(provenance.read_text(encoding="utf-8")) if provenance.exists() else {}
    with (source / "_manifest.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    names = {r["file"] for r in rows}
    if not rows or len(names) != len(rows) or names != {p.name for p in source.glob("*.txt")}:
        raise ValueError("说明书文件与清单不一致，或清单内存在重复文件名")
    pending = []
    count = 0
    for row in rows:
        name, drug = row["file"], row["drug"]
        if name != drug + ".txt" or Path(name).name != name or not drug:
            raise ValueError(f"药名与文件名不一致 {name}")
        raw = (source / name).read_bytes()
        text = raw.decode("utf-8")
        chunks = parse_txt_chunks(text, drug)
        if text.splitlines()[0].strip() != drug or not {"适应症", "用法用量"} <= {
            c["section_title"] for c in chunks
        } or not all(c["location_available"] for c in chunks):
            raise ValueError(f"药名、章节或原文位置校验失败 {name}")
        count += len(chunks)
        dest = target / name
        if dest.exists():
            if dest.read_bytes() != raw:
                raise ValueError(f"同名文档内容不同，请先核对 {name}")
        else:
            pending.append((dest, raw))
        records[drug] = {"sha256": hashlib.sha256(raw).hexdigest(), "source_url": row["source_url"]}
    target.mkdir(parents=True, exist_ok=True)
    provenance.parent.mkdir(parents=True, exist_ok=True)
    for dest, raw in pending:
        with dest.open("xb") as out:
            out.write(raw)
    tmp = provenance.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(records, ensure_ascii=False, sort_keys=True, indent=2), encoding="utf-8")
    os.replace(tmp, provenance)
    return {"documents": len(rows), "added": len(pending), "chunks": count}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    print(import_leaflets(parser.parse_args().source))
