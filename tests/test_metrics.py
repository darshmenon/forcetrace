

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
