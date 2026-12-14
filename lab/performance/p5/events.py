from statistics import mean, median, quantiles


def validate(events, run, correct, pids, streams):
    ids, names, times = zip(*events, strict=True)
    if (
        set(ids) != {run}
        or names != ("save", "found", "success")
        or sorted(times) != list(times)
        or not correct
        or len(pids) != 1
        or len(streams) != 1
    ):
        raise ValueError("invalid trace")
    return times[-1] - times[0]


def summarize(values, limit):
    good = [v for v in values if v is not None]
    return dict(
        n=len(values),
        success=len(good),
        median=median(good) if good else None,
        quartiles=quantiles(good, method="inclusive") if len(good) > 1 else [],
        capped_mean=mean(limit if v is None else v for v in values),
    )
