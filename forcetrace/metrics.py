import math
"""Contact-force metrics for one run. Pure numpy."""
from dataclasses import dataclass

import numpy as np


@dataclass
class Params:
    contact_n: float = 0.5        # N on the contact channel (f_axial) that counts as touching
    insert_depth: float = 0.027   # m of depth that counts as inserted (0.9 x a 30 mm hole)
    jam_time: float = 3.0         # s of sustained contact with no depth progress that counts as a jam
    jam_progress: float = 0.001   # m of depth gained inside that window that still counts as progress
    settle_band: float = 0.05     # fraction of steady force
    settle_floor: float = 0.1     # N, minimum band half-width
    surface_z: float = None       # derive depth = surface_z - z when there is no depth column
    touchdown_gap_s: float = 0.04  # contact breaks shorter than this are bounce, not a new touchdown
    min_stance_s: float = 0.03     # a contact run shorter than this after merging is not counted as a touchdown
    min_steady_n: float = 1.0     # overshoot % is reported only above this steady force (a landing then a light press reads absurd)
    surface_tol: float = 0.002    # m above the surface within which force counts as contact; None = no depth gate


def _trapz(y, x):
    return float(np.sum(0.5 * (y[1:] + y[:-1]) * np.diff(x))) if len(x) > 1 else 0.0


def touchdowns(t, touching, gap_s=0.04, min_stance_s=0.03):
    """(raw, debounced) touchdown counts. A touchdown is the start of a run of contact samples. Debounced: runs
    separated by a break shorter than gap_s are merged, then runs shorter than min_stance_s are dropped."""
    tc = np.asarray(touching, dtype=bool)
    edges = np.diff(np.concatenate([[0], tc.astype(int), [0]]))
    starts, ends = np.nonzero(edges == 1)[0], np.nonzero(edges == -1)[0] - 1
    if not len(starts):
        return 0, 0
    runs = [[t[a], t[b]] for a, b in zip(starts, ends)]
    merged = [runs[0]]
    for a, b in runs[1:]:
        if a - merged[-1][1] < gap_s:
            merged[-1][1] = b
        else:
            merged.append([a, b])
    return len(runs), sum(1 for a, b in merged if b - a >= min_stance_s)


def touchdown_times(t, touching, gap_s=0.04, min_stance_s=0.03):
    """Start times of the debounced touchdowns (same merging and dropping as `touchdowns`)."""
    tc = np.asarray(touching, dtype=bool)
    edges = np.diff(np.concatenate([[0], tc.astype(int), [0]]))
    starts, ends = np.nonzero(edges == 1)[0], np.nonzero(edges == -1)[0] - 1
    if not len(starts):
        return []
    merged = [[t[starts[0]], t[ends[0]]]]
    for a, b in zip(starts[1:], ends[1:]):
        if t[a] - merged[-1][1] < gap_s:
            merged[-1][1] = t[b]
        else:
            merged.append([t[a], t[b]])
    return [a for a, b in merged if b - a >= min_stance_s]


def touchdown_runs(t, touching, gap_s=0.04, min_stance_s=0.03):
    """[(start_index, end_index)] of the debounced touchdowns, same merging and dropping as `touchdowns`."""
    tc = np.asarray(touching, dtype=bool)
    edges = np.diff(np.concatenate([[0], tc.astype(int), [0]]))
    starts, ends = np.nonzero(edges == 1)[0], np.nonzero(edges == -1)[0] - 1
    if not len(starts):
        return []
    merged = [[starts[0], ends[0]]]
    for a, b in zip(starts[1:], ends[1:]):
        if t[a] - t[merged[-1][1]] < gap_s:
            merged[-1][1] = b
        else:
            merged.append([a, b])
    return [(a, b) for a, b in merged if t[b] - t[a] >= min_stance_s]


def per_touchdown(d, touching, p=Params()):
    """One dict per touchdown: start time, stance duration, peak force, impulse, and the first-peak overshoot over the
    stance's own median force. For repeated contact (walking feet); a single insertion has one entry."""
    t, fm = d["t"], d["force"]
    out = []
    for a, b in touchdown_runs(t, touching, p.touchdown_gap_s, p.min_stance_s):
        seg = fm[a:b + 1]
        steady = float(np.median(seg))
        out.append({"t": float(t[a]), "stance_s": float(t[b] - t[a]), "peak_force_n": float(seg.max()),
                    "impulse_ns": _trapz(seg, t[a:b + 1]),
                    "overshoot_pct": float(max(0.0, (seg.max() - steady) / steady * 100.0)) if steady >= p.min_steady_n else None})
    return out


def stride_stats(starts):
    """(cadence_hz, interval_cv) from touchdown start times: touchdowns per second, and the standard deviation of the
    gaps between touchdowns over their mean. Both None below 4 touchdowns. A description of regularity, not a verdict."""
    if len(starts) < 4:
        return None, None
    gaps = np.diff(np.asarray(starts, dtype=float))
    mean = float(gaps.mean())
    return (1.0 / mean, float(gaps.std() / mean)) if mean > 0 else (None, None)


def analyze(d, p=Params()):
    """Metrics dict for a loaded run (see io.load). Values that do not apply are None."""
    t, fa, fm = d["t"], d["f_axial"], d["force"]
    depth = d.get("depth")
    if depth is None and "z" in d and p.surface_z is not None:
        depth = p.surface_z - d["z"]
    m = {"samples": int(len(t)), "duration_s": float(t[-1] - t[0])}
    m["peak_force_n"] = float(fm.max())
    m["peak_force_t"] = float(t[fm.argmax()])
    m["peak_axial_n"] = float(fa.max())
    if "moment" in d:
        m["peak_moment_nm"] = float(np.abs(d["moment"]).max())
    if "f_lateral" in d:
        m["peak_lateral_n"] = float(d["f_lateral"].max())

    touching = fa > p.contact_n
    gated = depth is not None and p.surface_tol is not None
    if gated:                       # a commanded spring force during free descent is not contact
        touching = touching & (depth > -p.surface_tol)
    m["contact_threshold_n"] = p.contact_n
    m["contact_depth_gated"] = bool(gated)
    m["time_in_contact_s"] = _trapz(touching.astype(float), t)
    m["duty_factor"] = m["time_in_contact_s"] / m["duration_s"] if m["duration_s"] > 0 else None
    m["touchdowns_raw"], m["touchdowns"] = touchdowns(t, touching, p.touchdown_gap_s, p.min_stance_s)
    m["cadence_hz"], m["interval_cv"] = stride_stats(touchdown_times(t, touching, p.touchdown_gap_s, p.min_stance_s))
    m["touchdown_stats"] = per_touchdown(d, touching, p)
    m["impulse_ns"] = _trapz(np.where(touching, fm, 0.0), t)
    ic = int(np.argmax(touching)) if touching.any() else None
    m["lateral_axial_ratio"] = None   # median |lateral| / axial while touching: a high value hints at wedging, not a verdict
    if "f_lateral" in d and touching.any():
        m["lateral_axial_ratio"] = float(np.median(np.abs(d["f_lateral"][touching]) / np.maximum(fa[touching], 1e-9)))
    m["first_contact_t"] = float(t[ic]) if ic is not None else None
    m["mean_force_in_contact_n"] = float(fm[touching].mean()) if touching.any() else None

    m["final_depth_m"] = m["max_depth_m"] = m["insertion_t"] = m["time_to_insert_s"] = m["inserted"] = None
    ins = None
    if depth is not None:
        m["final_depth_m"] = float(depth[-1])
        m["max_depth_m"] = float(depth.max())
        hit = np.nonzero(depth >= p.insert_depth)[0]
        m["inserted"] = bool(len(hit))
        if len(hit):
            ins = int(hit[0])
            m["insertion_t"] = float(t[ins])
            if ic is not None:
                m["time_to_insert_s"] = float(max(0.0, t[ins] - t[ic]))

    # jam: contact held for jam_time while depth does not advance, and the part never went in
    m["jammed"] = None
    m["jam_t"] = None
    if depth is not None:
        m["jammed"] = False
        if not m["inserted"] and ic is not None:
            # for every sample i: the window [i, j) spans jam_time; jam if contact never broke and net depth gain is tiny
            j = np.minimum(np.searchsorted(t, t + p.jam_time), len(t) - 1)
            ok = t[j] - t >= p.jam_time - 1e-9
            bad = np.concatenate([[0], np.cumsum(~touching)])
            all_touching = (bad[j + 1] - bad[np.arange(len(t))]) == 0
            stuck = ok & all_touching & (depth[j] - depth < p.jam_progress)
            if stuck.any():
                k = int(np.argmax(stuck))
                m["jammed"], m["jam_t"] = True, float(t[k])
    # a jam first seen within the last jam_time of the log may be a search still in progress
    m["unfinished"] = bool(m["jammed"] and (t[-1] - m["jam_t"]) < 2 * p.jam_time)

    # overshoot and settling of the axial force on the contact segment (first contact until insertion / end)
    m["steady_force_n"] = m["overshoot_pct"] = m["settling_time_s"] = None
    if ic is not None:
        end = ins if ins is not None and ins > ic else len(t) - 1
        seg_t, seg = t[ic:end + 1], fa[ic:end + 1]
        if len(seg) >= 10:
            tail = seg[int(len(seg) * 0.8):]
            steady = float(np.median(tail))
            m["steady_force_n"] = steady
            m["overshoot_n"] = float(max(0.0, seg.max() - steady))
            if steady >= max(p.contact_n, p.min_steady_n):
                m["overshoot_pct"] = float(max(0.0, (seg.max() - steady) / steady * 100.0))
                band = max(p.settle_band * steady, p.settle_floor)
                out = np.nonzero(np.abs(seg - steady) > band)[0]
                m["settling_time_s"] = float(seg_t[out[-1] + 1] - seg_t[0]) if len(out) and out[-1] + 1 < len(seg) \
                    else (0.0 if not len(out) else None)
    return m


def wilson(k, n, z=1.96):
    """95% Wilson interval for k successes in n runs."""
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def success_summary(metrics_list):
    """One line: runs inserted out of runs with a verdict, with a 95% Wilson interval.
    Runs with NO DEPTH DATA are left out of the count."""
    vs = [verdict(m) for m in metrics_list]
    n = sum(v != "NO DEPTH DATA" for v in vs)
    k = sum(v == "INSERTED" for v in vs)
    if n == 0:
        return "inserted: no run has depth data"
    lo, hi = wilson(k, n)
    skipped = len(vs) - n
    extra = f", {skipped} without depth data left out" if skipped else ""
    return f"inserted: {k}/{n} ({100 * k / n:.0f}%, 95% Wilson interval {100 * lo:.0f}-{100 * hi:.0f}%){extra}"


def verdict(m):
    if m.get("inserted"):
        return "INSERTED"
    if m.get("jammed"):
        return "UNFINISHED" if m.get("unfinished") else "JAMMED"
    if m.get("inserted") is False:
        return "NOT INSERTED"
    return "NO DEPTH DATA"
