"""Measure offline retrieval using a private manifest of labelled vehicle crops."""

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from statistics import median
from time import perf_counter

import numpy as np
from PIL import Image

from appearance_model import AppearanceModel, MODEL


def embed_files(root, entries, model, seen):
    if not isinstance(entries, list) or not entries:
        raise ValueError("Include a nonempty gallery and query set.")
    vectors = []
    for entry in entries:
        image = (root / entry["file"]).resolve()
        identity = entry["vehicle"]
        if not image.is_relative_to(root) or not isinstance(identity, str) or not identity.strip():
            raise ValueError("Keep crops beside the manifest and label each with a vehicle identity.")
        if image.stat().st_size > 8 * 1024 * 1024:
            raise ValueError("Each crop must be at most 8 MB.")
        content = image.read_bytes()
        digest = sha256(content).digest()
        if digest in seen:
            raise ValueError("Use different image bytes for every gallery and query entry.")
        seen.add(digest)
        with Image.open(BytesIO(content), formats=["JPEG", "PNG", "WEBP"]) as photo:
            if min(photo.size) < 32 or max(photo.size) > 4096:
                raise ValueError("Vehicle crops must be between 32 and 4096 pixels per side.")
            photo.load()
            start = perf_counter()
            vector = model.embed(photo)
            vectors.append((identity, vector, (perf_counter() - start) * 1000))
    return vectors


def evaluate(manifest, model, source, threshold):
    config = json.loads(manifest.read_text(encoding="utf-8-sig"))
    if not 2 <= len(config["gallery"]) <= 200 or len(config["queries"]) > 2000:
        raise ValueError("Use 2 to 200 gallery crops and at most 2000 queries.")
    seen = set()
    gallery = embed_files(manifest.parent, config["gallery"], model, seen)
    queries = embed_files(manifest.parent, config["queries"], model, seen)
    gallery_ids = [identity for identity, _, _ in gallery]
    if len(set(gallery_ids)) < 2:
        raise ValueError("Include at least two different vehicles in the gallery.")
    vectors = np.asarray([vector for _, vector, _ in gallery])
    rank_counts = {key: 0 for key in (1, 5, 10)}
    positive = negative = false_accepts = 0
    for identity, vector, _ in queries:
        scores = np.clip(vectors @ vector, -1, 1)
        if identity not in gallery_ids:
            negative += 1
            false_accepts += int(scores.max() >= threshold)
            continue
        positive += 1
        # Count tied impostors first so a gallery reordering cannot inflate recall.
        true_score = max(score for score, candidate in zip(scores, gallery_ids) if candidate == identity)
        rank = 1 + sum(candidate != identity and score >= true_score for score, candidate in zip(scores, gallery_ids))
        for key in rank_counts:
            rank_counts[key] += int(rank <= key)
    if not positive or not negative:
        raise ValueError("Include query vehicles both present in and absent from the gallery.")
    return {
        "format": "traxis-evaluation-v1", "kind": "appearance", "source": source, "model": MODEL,
        "gallery_size": len(gallery), "positive_queries": positive, "negative_queries": negative,
        **{f"top{key}": count for key, count in rank_counts.items()},
        "false_accepts": false_accepts, "threshold": threshold,
        "median_embedding_ms": round(median(elapsed for _, _, elapsed in queries), 3),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--model", required=True, type=Path)
    parser.add_argument("--source", required=True, choices=["synthetic", "held-out-replay", "physical-cameras"])
    parser.add_argument("--threshold", required=True, type=float, help="Proposed cosine similarity threshold to evaluate")
    args = parser.parse_args()
    if not -1 <= args.threshold <= 1:
        parser.error("Choose a cosine threshold from -1 to 1.")
    try:
        report = evaluate(args.manifest.resolve(), AppearanceModel(args.model), args.source, args.threshold)
    except (KeyError, TypeError, ValueError, OSError) as error:
        parser.error(str(error))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
