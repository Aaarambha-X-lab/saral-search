#!/usr/bin/env bash
# Fetch the evaluation corpus. Run before tools/load_esci.py on a fresh machine.
#
#   ./ops/bin/fetch-corpus.sh            # ESCI shards only (fast, ~110MB each)
#   ./ops/bin/fetch-corpus.sh --enriched # + esci-s metadata (3.4GB, one-off)
#
# 🔴 WHY THIS EXISTS. The corpus was rebuilt from `/tmp/esci0.parquet` for
# months and NOTHING in the repo said where that file came from -- no script, no
# URL, no line of documentation. When /tmp was cleaned the corpus could not be
# rebuilt, and the provenance had to be reconstructed by matching the loader's
# column names against candidate mirrors. A dataset you cannot re-fetch is a
# dataset you do not have.
#
# LICENCES -- both permit commercial use, which is why these two and not the
# larger alternatives:
#   ESCI    Apache-2.0  github.com/amazon-science/esci-data
#   esci-s  Apache-2.0  github.com/shuttie/esci-s
# Amazon Reviews'23 is bigger and states NO data licence; ABO and the H&M set
# are CC BY-NC. None of those can ship in something a customer sees.
set -euo pipefail

DEST="${CSEARCH_CORPUS_DIR:-/tmp}"
ENRICHED=0
[ "${1:-}" = "--enriched" ] && ENRICHED=1

# The tasksource mirror carries the ESCI examples ALREADY JOINED to product
# metadata in one parquet, which is the shape tools/load_esci.py reads. The
# upstream amazon-science repo ships examples and products separately.
BASE="https://huggingface.co/datasets/tasksource/esci/resolve/main/data"
SHARDS=(
  "train-00000-of-00011-2d36455632bef8a2.parquet"
  "train-00001-of-00011-18b81793a483996f.parquet"
  "train-00002-of-00011-71f741fdff9a6f54.parquet"
  "train-00003-of-00011-986bc53b83688d99.parquet"
  "train-00004-of-00011-207d8e840a42bc39.parquet"
  "train-00005-of-00011-14047762cd2d57cc.parquet"
)

fetch() {  # url dest
  local url="$1" out="$2"
  if [ -s "$out" ]; then
    echo "  have  $(basename "$out")  ($(du -h "$out" | cut -f1))"
    return
  fi
  echo "  get   $(basename "$out")"
  # -f so a 404 is a failure rather than an HTML error page written to the
  # destination and later parsed as parquet.
  curl -fsSL --retry 3 -o "$out.part" "$url"
  mv "$out.part" "$out"
}

echo "corpus -> $DEST"
i=0
for s in "${SHARDS[@]}"; do
  fetch "$BASE/$s" "$DEST/esci${i}.parquet"
  i=$((i + 1))
done

if [ "$ENRICHED" = "1" ]; then
  echo
  echo "esci-s enriched metadata (1.66M products: price, ratings, attributes,"
  echo "category, reviews -- 91.5% of ESCI). 3.4GB, one-off."
  fetch "https://esci-s.s3.amazonaws.com/esci.json.zst" "$DEST/esci_s.json.zst"
  # Verify rather than trust the exit code: a truncated download decompresses
  # for a while and then fails in the middle of an ingest, hours in.
  echo "  verifying archive integrity"
  zstd -t "$DEST/esci_s.json.zst"
fi

echo
echo "ready. next:"
echo "  ./ops/bin/init-db.sh"
echo "  uv run python tools/load_esci.py --products 5000"
