import pytest


def test_stride_stats_regular_vs_irregular():
    import numpy as np
    from forcetrace.metrics import stride_stats, touchdown_times
    t = np.arange(0, 10, 0.005)
    reg = (t % 0.4) < 0.2                                  # 2.5 Hz trot-like contact
    hz, cv = stride_stats(touchdown_times(t, reg))
    assert abs(hz - 2.5) < 0.05 and cv < 0.02
    irr = reg & ~(((t % 1.6) >= 0.8) & ((t % 1.6) < 1.2))   # every fourth step dropped
    hz2, cv2 = stride_stats(touchdown_times(t, irr))
    assert cv2 > 0.2
    assert stride_stats([0.0, 0.4, 0.8]) == (None, None)    # too few touchdowns


def _run(t, fa, depth):
    import numpy as np
    return {"t": np.asarray(t, float), "f_axial": np.asarray(fa, float), "force": np.asarray(fa, float),
            "depth": np.asarray(depth, float)}


def test_per_touchdown_metrics_and_light_press_overshoot_gate():
    import numpy as np
    from forcetrace.metrics import analyze
    t = np.arange(0, 3, 0.01)
    fa = np.zeros_like(t)
    for s in (0.2, 1.2, 2.2):
        i = int(s / 0.01)
        fa[i:i + 50] = 5.0
    m = analyze(_run(t, fa, np.zeros_like(t)))
    assert len(m["touchdown_stats"]) == 3 and abs(m["touchdown_stats"][0]["peak_force_n"] - 5.0) < 1e-9
    # landing spike then a very light press: overshoot % is not reported below min_steady_n
    fa2 = np.zeros_like(t); fa2[100:200] = 0.6; fa2[100:105] = 5.0
    m2 = analyze(_run(t, fa2, np.zeros_like(t)))
    assert m2["overshoot_pct"] is None and m2["overshoot_n"] > 4


def test_jam_seen_near_log_end_is_unfinished():
    import numpy as np
    from forcetrace.metrics import analyze, verdict
    t = np.arange(0, 8, 0.01)
    fa = np.where(t > 1.0, 5.0, 0.0)
    m = analyze(_run(t, fa, np.zeros_like(t)))          # stuck from t=1, log ends at 8: jam long established
    assert verdict(m) == "JAMMED"
    t2 = np.arange(0, 4.5, 0.01)
    m2 = analyze(_run(t2, np.where(t2 > 1.0, 5.0, 0.0), np.zeros_like(t2)))   # jam only just detectable
    assert verdict(m2) == "UNFINISHED"


def test_tare_lowpass_and_moment(tmp_path):
    import numpy as np
    from forcetrace.io import load, lowpass, tare
    from forcetrace.metrics import analyze
    t = np.arange(0, 2, 0.002)
    rng = np.random.default_rng(0)
    fz = 2.0 + rng.normal(0, 0.5, len(t))
    fz[t > 1.0] += 5.0
    p = tmp_path / "l.csv"
    p.write_text("t,fz,torque\n" + "\n".join(f"{a},{b},{0.1 + 0.01 * i}" for i, (a, b) in enumerate(zip(t, fz))))
    d = load(str(p))
    assert abs(analyze(d)["peak_moment_nm"] - (0.1 + 0.01 * (len(t) - 1))) < 1e-6
    d2 = tare(d, 0.5)
    assert abs(d2["f_axial"][t <= 0.5].mean()) < 1e-9 and np.allclose(d2["force"], np.abs(d2["f_axial"]))
    d3 = lowpass(d2, 10.0)
    assert d3["f_axial"][t < 0.9].std() < 0.3 * d2["f_axial"][t < 0.9].std()
    assert d3["f_axial"][t > 1.2].mean() > 4.0           # the step survives
    import pytest
    with pytest.raises(ValueError):
        tare(d, 0)


def test_torque_axis_columns_give_peak_moment(tmp_path):
    import numpy as np
    from forcetrace.io import load, lowpass, tare
    from forcetrace.metrics import analyze
    p = tmp_path / "t.csv"
    rows = [f"{i * 0.01},1.0,{0.5 + (0.3 if i == 80 else 0)},{0.4 if i == 80 else 0},0" for i in range(100)]
    p.write_text("t,fz,mx,my,mz\n" + "\n".join(rows))
    d = load(str(p))
    assert analyze(d)["peak_moment_nm"] == np.float64(np.hypot(0.8, 0.4))
    d2 = tare(d, 0.5)                    # the 0.5 N m bias on mx goes away before the magnitude is taken
    assert abs(analyze(d2)["peak_moment_nm"] - 0.5) < 1e-9 and np.allclose(d2["moment"][:50], 0)
    assert analyze(lowpass(d2, 5.0))["peak_moment_nm"] < 0.5


@pytest.mark.parametrize("flag", ["--tare", "--lowpass"])
def test_cli_rejects_zero_filter_values(tmp_path, capsys, flag):
    from forcetrace.cli import main
    p = tmp_path / "z.csv"
    p.write_text("t,fz\n0,1\n0.1,1\n0.2,1\n")
    assert main(["analyze", str(p), flag, "0"]) == 2
    assert "must be > 0" in capsys.readouterr().err


def test_success_summary_counts_and_interval():
    from forcetrace.metrics import success_summary, wilson
    ms = [{"inserted": True}] * 3 + [{"inserted": False, "jammed": True}] * 2 + [{}]
    s = success_summary(ms)
    assert "3/5" in s and "60%" in s and "1 without depth data" in s
    lo, hi = wilson(3, 5)
    assert 0.2 < lo < 0.3 and 0.8 < hi < 0.9


def test_success_summary_empty():
    from forcetrace.metrics import success_summary, wilson
    assert "no run" in success_summary([{}])
    assert wilson(0, 0) == (0.0, 1.0)
