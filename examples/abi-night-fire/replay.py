"""Rebuild the six registered GOES-18 nighttime frames on ABI's native grid."""

import argparse
from contextlib import ExitStack
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen
from zoneinfo import ZoneInfo

import h5py
import numpy as np
from pyproj import Proj


HERE = Path(__file__).resolve().parent
ORIGIN = "https://noaa-goes18.s3.us-east-1.amazonaws.com/"
BOUNDS = (-118.78, 33.95, -117.88, 34.36)
FIRE = (10, 11, 30, 31)
THRESHOLD = 15.0
LOCAL = ZoneInfo("America/Los_Angeles")


def scalar(dataset, key):
    return np.asarray(dataset.attrs[key]).item()


def raw_file(obj, cache, fetch):
    path = cache / Path(obj["key"]).name
    if not path.exists() and fetch:
        with urlopen(ORIGIN + obj["key"], timeout=45) as response:
            data = response.read(obj["bytes"] + 1)
        if len(data) != obj["bytes"] or sha256(data).hexdigest() != obj["sha256"]:
            raise ValueError(f"Download differs from registered object: {path.name}")
        cache.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=cache, delete=False) as temp:
            temp.write(data)
        Path(temp.name).replace(path)
    if not path.is_file():
        raise FileNotFoundError(
            f"{path.name} is missing. Supply the cache or use --fetch."
        )
    if (
        path.stat().st_size != obj["bytes"]
        or sha256(path.read_bytes()).hexdigest() != obj["sha256"]
    ):
        raise ValueError(f"Cache differs from the registered bytes: {path.name}")
    return path


def axis(f, name):
    d = f[name]
    return d[:].astype(float) * scalar(d, "scale_factor") + scalar(d, "add_offset")


def navigation(f):
    g = f["goes_imager_projection"]
    return {
        "proj": "geos",
        "h": scalar(g, "perspective_point_height"),
        "lon_0": scalar(g, "longitude_of_projection_origin"),
        "a": scalar(g, "semi_major_axis"),
        "b": scalar(g, "semi_minor_axis"),
        "sweep": scalar(g, "sweep_angle_axis").decode(),
    }


def index_slice(values, minimum, maximum):
    step = abs(values[1] - values[0])
    indices = np.flatnonzero((values >= minimum - step) & (values <= maximum + step))
    if not indices.size:
        raise ValueError("The geographic crop falls outside the ABI sector")
    return slice(indices[0], indices[-1] + 1)


def edges(centres):
    step = np.diff(centres)
    return np.r_[
        centres[0] - step[0] / 2, centres[:-1] + step / 2, centres[-1] + step[-1] / 2
    ]


def grid(f):
    params = navigation(f)
    proj = Proj(**params)
    west, south, east, north = BOUNDS
    lon, lat = np.meshgrid(np.linspace(west, east, 33), np.linspace(south, north, 33))
    x, y = proj(lon, lat)
    fx, fy = axis(f, "x") * params["h"], axis(f, "y") * params["h"]
    ri, ci = index_slice(fy, y.min(), y.max()), index_slice(fx, x.min(), x.max())
    gx, gy = fx[ci], fy[ri]
    lon, lat = proj(*np.meshgrid(gx, gy), inverse=True)
    keep = (lon >= west) & (lon <= east) & (lat >= south) & (lat <= north)
    edge_lon, edge_lat = proj(*np.meshgrid(edges(gx), edges(gy)), inverse=True)
    exported = {
        "rows": len(gy),
        "cols": len(gx),
        "first_row": int(ri.start),
        "first_col": int(ci.start),
        "bounds": list(BOUNDS),
        "inside": keep.astype(int).ravel().tolist(),
        "centres": np.stack((lon, lat), axis=-1).reshape(-1, 2).round(5).tolist(),
        "corners": np.stack((edge_lon, edge_lat), axis=-1)
        .reshape(-1, 2)
        .round(5)
        .tolist(),
        "projection": params,
    }
    return (ri, ci), keep, exported


def temperature(f, window, band):
    d = f["CMI"]
    if f["band_id"][0] != band or scalar(d, "units") != b"K":
        raise ValueError("Expected an ABI thermal band in kelvin")
    raw = d[window]
    lo, hi = d.attrs["valid_range"]
    valid = (
        (f["DQF"][window] == 0)
        & (raw != scalar(d, "_FillValue"))
        & (raw >= lo)
        & (raw <= hi)
    )
    return np.where(
        valid,
        raw.astype(float) * scalar(d, "scale_factor") + scalar(d, "add_offset"),
        np.nan,
    )


def rounded_array(a, inside):
    return [
        round(float(x), 3) if ok and np.isfinite(x) else None
        for x, ok in zip(a.ravel(), inside.ravel(), strict=True)
    ]


def measure(files, window, inside):
    t7 = temperature(files["C07"], window, 7)
    t14 = temperature(files["C14"], window, 14)
    delta = t7 - t14
    valid = inside & np.isfinite(delta)
    mask_d = files["FDC"]["Mask"]
    mask = mask_d[window]
    good_mask = inside & (mask != scalar(mask_d, "_FillValue"))
    fdc = np.isin(mask, FIRE) & good_mask
    peak = int(np.nanargmax(np.where(valid, delta, np.nan))) if valid.any() else None
    quality = {}
    for name in ("C07", "C14"):
        q = files[name]["DQF"][window]
        quality[name.lower() + "_dqf"] = [
            int(value) if ok else None
            for value, ok in zip(q.ravel(), inside.ravel(), strict=True)
        ]
    return {
        **quality,
        "c07_k": rounded_array(t7, inside),
        "c14_k": rounded_array(t14, inside),
        "difference_k": rounded_array(delta, inside),
        "fdc_mask": [
            int(value) if ok else None
            for value, ok in zip(mask.ravel(), good_mask.ravel(), strict=True)
        ],
        "counts": {
            "inside": int(inside.sum()),
            "paired_valid": int(valid.sum()),
            "at_least_15k": int((valid & (delta >= THRESHOLD)).sum()),
            "fdc_processed_or_saturated": int(fdc.sum()),
            "fdc_saturated": int((good_mask & np.isin(mask, (11, 31))).sum()),
            "fdc_without_paired_temperature": int((fdc & ~valid).sum()),
        },
        "peak_pixel": peak,
        "max_difference_k": round(float(delta.flat[peak]), 3)
        if peak is not None
        else None,
    }


def build(entries, cache, fetch):
    nav = None
    frames = []
    for entry in entries:
        out = {k: entry[k] for k in ("date", "hour_utc", "scan_start_id")}
        if any(v is None for v in entry["objects"].values()):
            frames.append({**out, "status": "missing"})
            continue
        with ExitStack() as stack:
            files = {
                n: stack.enter_context(h5py.File(raw_file(o, cache, fetch), "r"))
                for n, o in entry["objects"].items()
            }
            starts = {scalar(f, "time_coverage_start").decode() for f in files.values()}
            if len(starts) != 1:
                raise ValueError("The three files must describe the same scan")
            start = starts.pop()
            dt = datetime.fromisoformat(start.replace("Z", "+00:00"))
            if (
                dt.strftime("%Y%j%H%M%S%f")[:14] != entry["scan_start_id"]
                or dt.hour != entry["hour_utc"]
                or dt.date().isoformat() != entry["date"]
            ):
                raise ValueError("The scan clock differs from the locked selection")
            for f in files.values():
                if (
                    scalar(f, "platform_ID") != b"G18"
                    or scalar(f, "scene_id") != b"CONUS"
                ):
                    raise ValueError("Unexpected platform or sector")
                coords = (axis(f, "x"), axis(f, "y"), navigation(f))
                if nav is None:
                    nav = coords
                    window, inside, geo = grid(f)
                if not (
                    np.array_equal(coords[0], nav[0])
                    and np.array_equal(coords[1], nav[1])
                    and coords[2] == nav[2]
                ):
                    raise ValueError("Products do not share the native navigation grid")
            out.update(measure(files, window, inside))
            out.update(
                status="observed",
                start_utc=start,
                local_start=dt.astimezone(LOCAL).isoformat(),
                end_utc={
                    name: scalar(f, "time_coverage_end").decode()
                    for name, f in files.items()
                },
            )
        frames.append(out)
    if nav is None:
        raise ValueError("No complete scan is available")
    return {"schema_version": "abi-night-fire/1", "grid": geo, "frames": frames}


def figure(report, dest):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import Normalize

    geo = report["grid"]
    west, south, east, north = geo["bounds"]
    rows, cols = geo["rows"], geo["cols"]
    corners = np.asarray(geo["corners"]).reshape(rows + 1, cols + 1, 2)
    centres = np.asarray(geo["centres"])
    fig, axes = plt.subplots(2, 3, figsize=(11, 5.8), constrained_layout=True)
    norm = Normalize(-5, 45, clip=True)
    cmap = plt.get_cmap("inferno").with_extremes(bad="#8596a5")
    for ax, f in zip(axes.flat, report["frames"], strict=True):
        ax.set(
            xlim=(west, east),
            ylim=(south, north),
            aspect=1 / np.cos(np.deg2rad((north + south) / 2)),
        )
        if f["status"] == "missing":
            ax.set_title("Missing scan")
            continue
        values = np.asarray(f["difference_k"], dtype=float).reshape(rows, cols)
        ax.pcolormesh(
            corners[:, :, 0],
            corners[:, :, 1],
            values,
            cmap=cmap,
            norm=norm,
            shading="flat",
        )
        official = np.isin(f["fdc_mask"], FIRE)
        ax.scatter(
            *centres[official].T,
            s=20,
            facecolors="none",
            edgecolors="#38f0d6",
            linewidths=0.8,
        )
        ax.set_title(
            datetime.fromisoformat(f["local_start"]).strftime("%b %d · %H:%M PST"),
            fontsize=10,
        )
        ax.tick_params(labelsize=7)
        ax.set_xlabel("Longitude (°E)", fontsize=8)
    for ax in axes[:, 0]:
        ax.set_ylabel("Latitude (°N)", fontsize=8)
    fig.colorbar(
        plt.cm.ScalarMappable(norm=norm, cmap=cmap),
        ax=axes,
        shrink=0.8,
        label="3.9 µm minus 11.2 µm brightness temperature (K)",
        extend="both",
    )
    fig.suptitle(
        "GOES-18 ABI  |  Los Angeles fires, January 2025\nBefore (top) and event night (bottom) · Rings: NOAA fire flags · Gray: unavailable temperature or outside crop",
        fontsize=12,
    )
    fig.savefig(dest, dpi=145)
    plt.close(fig)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--cache", required=True, type=Path)
    cli.add_argument("--output", required=True, type=Path)
    cli.add_argument("--fetch", action="store_true")
    args = cli.parse_args()
    manifest = json.loads((HERE / "objects.json").read_bytes())
    report = build(manifest, args.cache, args.fetch)
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "scans.json").write_text(
        json.dumps(report, separators=(",", ":"), allow_nan=False) + "\n"
    )
    figure(report, args.output / "six-scans.png")
