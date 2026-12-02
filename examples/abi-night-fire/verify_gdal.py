"""Compare the public crop and counts to a second NetCDF reader and geotransform."""

import argparse
import json
from pathlib import Path

import numpy as np
import rasterio
from rasterio.warp import transform, transform_bounds
from rasterio.windows import Window, from_bounds


def open_field(path, name):
    return rasterio.open(f'NETCDF:"{path}":{name}')


def verify(case, cache):
    sources = json.loads(Path(__file__).with_name("objects.json").read_bytes())
    grid = case["grid"]
    w, s, e, n = grid["bounds"]
    shape = (grid["rows"], grid["cols"])
    win = Window(grid["first_col"], grid["first_row"], shape[1], shape[0])
    target_ids = {
        (int(y + win.row_off), int(x + win.col_off))
        for y, x in zip(
            *np.nonzero(np.array(grid["inside"]).reshape(shape)), strict=True
        )
    }
    for frame, entry in zip(case["frames"], sources, strict=True):
        if frame["scan_start_id"] != entry["scan_start_id"]:
            raise ValueError("Scan identity changed")
        if frame["status"] == "missing":
            if all(entry["objects"].values()):
                raise ValueError("Available scan marked missing")
            continue
        paths = {k: cache / Path(v["key"]).name for k, v in entry["objects"].items()}
        temp = {}
        for key, path in paths.items():
            if key == "FDC":
                continue
            with open_field(path, "CMI") as band, open_field(path, "DQF") as quality:
                bounds = transform_bounds(
                    "EPSG:4326", band.crs, w, s, e, n, densify_pts=41
                )
                space = from_bounds(*bounds, transform=band.transform)
                jj, ii = np.mgrid[
                    int(space.row_off) - 2 : int(space.row_off + space.height) + 3,
                    int(space.col_off) - 2 : int(space.col_off + space.width) + 3,
                ]
                gx, gy = band.transform * (ii.ravel() + 0.5, jj.ravel() + 0.5)
                lon, lat = np.asarray(transform(band.crs, "EPSG:4326", gx, gy))
                in_box = (lon >= w) & (lon <= e) & (lat >= s) & (lat <= n)
                actual_ids = set(
                    zip(jj.ravel()[in_box], ii.ravel()[in_box], strict=True)
                )
                if actual_ids != target_ids:
                    raise ValueError("GDAL recovered different native pixels")
                keep = np.asarray(grid["inside"], dtype=bool).reshape(shape)
                flag = quality.read(1, window=win)
                flags_for_page = np.array(frame[key.lower() + "_dqf"]).reshape(shape)
                np.testing.assert_array_equal(flag[keep], flags_for_page[keep])
                raw = band.read(1, window=win, masked=True).astype(float)
                vals = np.where(
                    keep & (flag == 0),
                    raw.filled(np.nan) * band.scales[0] + band.offsets[0],
                    np.nan,
                )
                printed = np.asarray(frame[key.lower() + "_k"], dtype=float).reshape(
                    shape
                )
                np.testing.assert_allclose(
                    vals, printed, atol=0.000501, rtol=0, equal_nan=True
                )
                temp[key] = vals
        difference = temp["C07"] - temp["C14"]
        np.testing.assert_allclose(
            difference,
            np.array(frame["difference_k"], dtype=float).reshape(shape),
            atol=0.000501,
            rtol=0,
            equal_nan=True,
        )
        with open_field(paths["FDC"], "Mask") as band:
            mask = band.read(1, window=win, masked=True).astype(float).filled(np.nan)
        np.testing.assert_equal(
            np.where(keep, mask, np.nan),
            np.array(frame["fdc_mask"], dtype=float).reshape(shape),
        )
        valid = np.isfinite(difference)
        flags = keep & np.isin(mask, [10, 11, 30, 31])
        counts = {
            "inside": len(target_ids),
            "paired_valid": int(valid.sum()),
            "at_least_15k": int((difference >= 15).sum()),
            "fdc_processed_or_saturated": int(flags.sum()),
            "fdc_saturated": int((keep & np.isin(mask, [11, 31])).sum()),
            "fdc_without_paired_temperature": int((flags & ~valid).sum()),
        }
        if (
            counts != frame["counts"]
            or round(float(np.nanmax(difference)), 3) != frame["max_difference_k"]
        ):
            raise ValueError(f"Mismatched statistics for {frame['start_utc']}")
        print(frame["start_utc"], counts)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cache", required=True, type=Path)
    p.add_argument("--report", required=True, type=Path)
    args = p.parse_args()
    verify(json.loads(args.report.read_bytes()), args.cache)
