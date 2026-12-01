#!/usr/bin/env python3
"""Create merged tile sample Parquet files with target sample count (10,000).

For each reference tile (`../../08_fill_2025/00_ref_imgs/*.tif`):
1. If the tile has == 10,000 samples, copy its Parquet file to the output directory.
2. If the tile has > 10,000 samples, downsample to 10,000 samples and write output.
3. If the tile has < 10,000 samples:
   a. Check neighbouring tiles (`gmw_srtm_tile_nearest_tiles.json`). If tile + neighbours
      provide >= 10,000 samples, keep all samples from the target tile and sample the
      remainder from the neighbours to reach 10,000.
   b. Otherwise, fall back to the project Level 2 tiles using
      `gmw_srtm_tile_key_prj_def_lut.json` and `gmw_srtm_tiles_prj_def_lut.json`.
      If tile + project Level 2 tiles provide >= 10,000 samples, keep all samples from
      the target tile and sample the remainder from the Level 2 project tiles.
   c. Otherwise, fall back to project Level 1 tiles (e.g. `GMW-04` for `GMW-04-007`).
      If >= 10,000 samples are available, keep all target tile samples and sample the
      remainder to reach 10,000; if > 0 but < 10,000 samples are available, output all
      available samples with a warning.
"""

import argparse
from collections import defaultdict
import glob
import json
import logging
import os
from pathlib import Path
import random
import shutil
from typing import Dict, List, Sequence

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import tqdm

logger = logging.getLogger(__name__)

TARGET_SAMPLES = 10000
DEFAULT_SEED = 42


def get_tile_name_from_ref_img(ref_img_path: str) -> str:
    """Extract tile identifier (e.g. 'N12E079') from a reference image path."""
    return Path(ref_img_path).stem.replace("_reference", "")


def get_parquet_num_rows(parquet_path: str) -> int:
    """Return number of rows in a Parquet file using metadata, or 0 if missing."""
    if not os.path.exists(parquet_path):
        return 0
    return int(pq.read_metadata(parquet_path).num_rows)


def build_level1_project_lut(prj_tiles_lut: Dict[str, List[str]]) -> Dict[str, List[str]]:
    """Group unique tile lists by Level 1 project ID (e.g. 'GMW-04' from 'GMW-04-007')."""
    lvl1_tiles: Dict[str, set] = defaultdict(set)
    for prj_id, tiles in prj_tiles_lut.items():
        parts = prj_id.split("-")
        lvl1_id = "-".join(parts[:2]) if len(parts) >= 2 else prj_id
        lvl1_tiles[lvl1_id].update(tiles)
    return {k: sorted(v) for k, v in lvl1_tiles.items()}


def sample_rows_from_tiles(
    source_tiles: Sequence[str],
    n_to_sample: int,
    tile_paths: Dict[str, str],
    tile_counts: Dict[str, int],
    rng: random.Random,
) -> pd.DataFrame:
    """Uniformly sample `n_to_sample` rows without replacement across `source_tiles`."""
    if n_to_sample <= 0:
        return pd.DataFrame()

    non_empty = [(t, tile_counts[t]) for t in source_tiles if tile_counts.get(t, 0) > 0]
    if not non_empty:
        return pd.DataFrame()

    total_avail = sum(count for _, count in non_empty)
    if n_to_sample >= total_avail:
        dfs = [pd.read_parquet(tile_paths[t]) for t, _ in non_empty]
        return pd.concat(dfs, ignore_index=True)

    chosen = np.sort(
        np.array(rng.sample(range(total_avail), n_to_sample), dtype=np.int64)
    )

    dfs = []
    offset = 0
    for tile_id, count in non_empty:
        end = offset + count
        left = int(np.searchsorted(chosen, offset, side="left"))
        right = int(np.searchsorted(chosen, end, side="left"))
        if right > left:
            local_idx = chosen[left:right] - offset
            df_tile = pd.read_parquet(tile_paths[tile_id])
            dfs.append(df_tile.iloc[local_idx])
        offset = end

    return pd.concat(dfs, ignore_index=True)


def create_merged_tile_samples(
    ref_imgs_glob: str,
    in_smpls_dir: str,
    out_smpls_dir: str,
    nearest_lut_file: str,
    prj_tiles_lut_file: str,
    tile_prj_lut_file: str,
    target_samples: int = TARGET_SAMPLES,
    rnd_seed: int = DEFAULT_SEED,
    overwrite: bool = True,
) -> Dict[str, int]:
    """Iterate through all reference tiles and build merged/sampled Parquet outputs."""
    os.makedirs(out_smpls_dir, exist_ok=True)

    ref_imgs = sorted(glob.glob(ref_imgs_glob))
    if not ref_imgs:
        raise FileNotFoundError(f"No reference images found matching: {ref_imgs_glob}")

    with open(nearest_lut_file, "r", encoding="utf-8") as f:
        nearest_lut: Dict[str, List[str]] = json.load(f)

    with open(prj_tiles_lut_file, "r", encoding="utf-8") as f:
        prj_tiles_lut: Dict[str, List[str]] = json.load(f)

    with open(tile_prj_lut_file, "r", encoding="utf-8") as f:
        tile_prj_lut: Dict[str, object] = json.load(f)

    lvl1_prj_tiles_lut = build_level1_project_lut(prj_tiles_lut)

    # Collect all known tile identifiers so metadata is cached once per file.
    ref_tile_names = [get_tile_name_from_ref_img(p) for p in ref_imgs]
    all_tiles = set(ref_tile_names)
    for nbrs in nearest_lut.values():
        all_tiles.update(nbrs)
    for tiles in prj_tiles_lut.values():
        all_tiles.update(tiles)

    tile_paths: Dict[str, str] = {}
    tile_counts: Dict[str, int] = {}
    for tile in sorted(all_tiles):
        parquet_path = os.path.join(in_smpls_dir, f"{tile}.parquet")
        tile_paths[tile] = parquet_path
        tile_counts[tile] = get_parquet_num_rows(parquet_path)

    rng = random.Random(rnd_seed)
    stats = {
        "total_tiles": len(ref_tile_names),
        "skipped_existing": 0,
        "copied_exact": 0,
        "downsampled": 0,
        "merged_neighbours": 0,
        "merged_prj_lv2": 0,
        "merged_prj_lv1": 0,
        "under_target_lv1": 0,
    }

    for tile in tqdm.tqdm(ref_tile_names, desc="Creating merged tile samples"):
        in_file = tile_paths[tile]
        out_file = os.path.join(out_smpls_dir, f"{tile}.parquet")

        if not overwrite and os.path.exists(out_file):
            stats["skipped_existing"] += 1
            continue

        n_tile = tile_counts.get(tile, 0)

        if n_tile == target_samples:
            shutil.copy2(in_file, out_file)
            stats["copied_exact"] += 1
            continue

        if n_tile > target_samples:
            df_tile = pd.read_parquet(in_file)
            df_out = df_tile.sample(n=target_samples, random_state=rnd_seed).reset_index(
                drop=True
            )
            df_out.to_parquet(out_file, index=False)
            stats["downsampled"] += 1
            continue

        # n_tile < target_samples: merge with fallback pools.
        needed = target_samples - n_tile
        df_tile = pd.read_parquet(in_file) if n_tile > 0 else None

        # 1. Try nearest neighbouring tiles.
        nbr_tiles = [t for t in nearest_lut.get(tile, []) if t != tile]
        n_nbr = sum(tile_counts.get(t, 0) for t in nbr_tiles)

        if n_tile + n_nbr >= target_samples:
            df_extra = sample_rows_from_tiles(
                nbr_tiles, needed, tile_paths, tile_counts, rng
            )
            source_label = "merged_neighbours"
        else:
            # 2. Fall back to project Level 2.
            if tile not in tile_prj_lut:
                raise KeyError(
                    f"Tile '{tile}' not found in tile project LUT: {tile_prj_lut_file}"
                )
            prj_val = tile_prj_lut[tile]
            prj_lv2_ids = prj_val if isinstance(prj_val, list) else [prj_val]

            lv2_tiles_set = set()
            for prj_id in prj_lv2_ids:
                lv2_tiles_set.update(prj_tiles_lut.get(prj_id, []))
            lv2_tiles = sorted(t for t in lv2_tiles_set if t != tile)
            n_lv2 = sum(tile_counts.get(t, 0) for t in lv2_tiles)

            if n_tile + n_lv2 >= target_samples:
                df_extra = sample_rows_from_tiles(
                    lv2_tiles, needed, tile_paths, tile_counts, rng
                )
                source_label = "merged_prj_lv2"
            else:
                # 3. Fall back to project Level 1.
                lv1_tiles_set = set()
                for prj_id in prj_lv2_ids:
                    parts = prj_id.split("-")
                    lvl1_id = "-".join(parts[:2]) if len(parts) >= 2 else prj_id
                    lv1_tiles_set.update(lvl1_prj_tiles_lut.get(lvl1_id, []))
                lv1_tiles = sorted(t for t in lv1_tiles_set if t != tile)
                n_lv1 = sum(tile_counts.get(t, 0) for t in lv1_tiles)

                total_avail = n_tile + n_lv1
                if total_avail == 0:
                    raise RuntimeError(
                        f"No samples available for tile '{tile}' across tile, "
                        f"neighbours, project Level 2 ({prj_lv2_ids}), or project Level 1."
                    )

                if total_avail < target_samples:
                    logger.warning(
                        "Tile '%s' only has %d samples (< %d) even at project Level 1 (%s).",
                        tile,
                        total_avail,
                        target_samples,
                        prj_lv2_ids,
                    )
                    stats["under_target_lv1"] += 1

                df_extra = sample_rows_from_tiles(
                    lv1_tiles, needed, tile_paths, tile_counts, rng
                )
                source_label = "merged_prj_lv1"

        if df_tile is not None and not df_extra.empty:
            df_out = pd.concat([df_tile, df_extra], ignore_index=True)
        elif df_tile is not None:
            df_out = df_tile.reset_index(drop=True)
        else:
            df_out = df_extra.reset_index(drop=True)

        df_out.to_parquet(out_file, index=False)
        stats[source_label] += 1

    return stats


def parse_args() -> argparse.Namespace:
    script_dir = Path(__file__).resolve().parent

    parser = argparse.ArgumentParser(
        description="Merge and sample tile Parquet files to 10,000 samples per tile."
    )
    parser.add_argument(
        "--ref-imgs",
        default=str((script_dir / "../../08_fill_2025/00_ref_imgs/*.tif").resolve()),
        help="Glob pattern for reference tile GeoTIFFs.",
    )
    parser.add_argument(
        "--in-dir",
        default="/bigdata/GlobalMangroveWatch/gmw_blue_carbon_v4_ext/simard_srtm_agb/data/agb_fill_intermeditates/extracted_tile_smpls",
        help="Directory containing extracted per-tile Parquet sample files.",
    )
    parser.add_argument(
        "--out-dir",
        default="/bigdata/GlobalMangroveWatch/gmw_blue_carbon_v4_ext/simard_srtm_agb/data/agb_fill_intermeditates/merged_tile_smpls",
        help="Output directory for merged per-tile Parquet sample files.",
    )
    parser.add_argument(
        "--nearest-lut",
        default=str((script_dir / "gmw_srtm_tile_nearest_tiles.json").resolve()),
        help="Path to nearest tiles JSON LUT.",
    )
    parser.add_argument(
        "--prj-tiles-lut",
        default=str(
            (
                script_dir
                / "../../08_fill_2025/01_create_tiles_vec/gmw_srtm_tiles_prj_def_lut.json"
            ).resolve()
        ),
        help="Path to project-to-tiles JSON LUT.",
    )
    parser.add_argument(
        "--tile-prj-lut",
        default=str(
            (
                script_dir
                / "../../08_fill_2025/01_create_tiles_vec/gmw_srtm_tile_key_prj_def_lut.json"
            ).resolve()
        ),
        help="Path to tile-to-project JSON LUT.",
    )
    parser.add_argument(
        "--target-samples",
        type=int,
        default=TARGET_SAMPLES,
        help="Target sample count per output tile (default: 10000).",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=DEFAULT_SEED,
        help="Random seed for reproducible sampling (default: 42).",
    )
    parser.add_argument(
        "--skip-existing",
        action="store_true",
        help="Skip tiles whose output Parquet file already exists.",
    )
    return parser.parse_args()


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(levelname)s - %(message)s",
    )
    args = parse_args()
    stats = create_merged_tile_samples(
        ref_imgs_glob=args.ref_imgs,
        in_smpls_dir=args.in_dir,
        out_smpls_dir=args.out_dir,
        nearest_lut_file=args.nearest_lut,
        prj_tiles_lut_file=args.prj_tiles_lut,
        tile_prj_lut_file=args.tile_prj_lut,
        target_samples=args.target_samples,
        rnd_seed=args.seed,
        overwrite=not args.skip_existing,
    )
    logger.info("Summary: %s", json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
