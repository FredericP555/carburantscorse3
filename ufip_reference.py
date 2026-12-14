"""Experimental C3 consumer of the public, versioned C1 UFIP reference.
No upstream writes, no UFIP request, no change to the R2 engines.
"""
from datetime import date, datetime, timezone
from hashlib import sha256
import io
import json
import os
import re
import time

import pandas as pd
import requests

import ufip_continuity as u

REPO = "FredericP555/carburantscorse1"
BRANCH = "ufip-reference-v1"
SCHEMA = "a4c-ufip-reference-v1"
REF_URL = f"https://api.github.com/repos/{REPO}/git/ref/heads/{BRANCH}"
OBS = "rotterdam_gazole_observed.csv"
DAILY = "rotterdam_gazole_daily.csv"
MANIFEST = "ufip-reference.json"


class ReferenceUnavailable(RuntimeError):
    """Transport failure only; malformed or inconsistent data fail closed."""


def get_bytes(url, request=requests.get, sleeper=time.sleep):
    headers = {"User-Agent": "A4C-C3-UFIP-reference/1.0"}
    if url == REF_URL:
        headers["Accept"] = "application/vnd.github+json"
        headers["X-GitHub-Api-Version"] = "2022-11-28"
        if os.environ.get("GH_TOKEN"):
            headers["Authorization"] = "Bearer " + os.environ["GH_TOKEN"]
    for attempt in range(3):
        try:
            response = request(url, headers=headers, timeout=30, allow_redirects=False)
            status = response.status_code
            if status == 429 or 500 <= status <= 599:
                raise ReferenceUnavailable(f"C1 reference HTTP {status}")
            if status != 200:
                raise ValueError(f"C1 reference unexpected HTTP {status}")
            return response.content
        except (requests.Timeout, requests.ConnectionError, ReferenceUnavailable) as exc:
            if attempt == 2:
                raise ReferenceUnavailable(f"C1 reference unavailable: {type(exc).__name__}") from exc
            sleeper(2 * (attempt + 1))
    raise AssertionError("unreachable")


def validate_snapshot(manifest, observed_bytes, daily_bytes):
    if manifest.get("schema") != SCHEMA or manifest.get("branch") != BRANCH:
        raise ValueError("Invalid C1 reference schema")
    previous = manifest.get("previous_commit")
    if previous is not None and (not isinstance(previous, str) or not re.fullmatch(r"[0-9a-f]{40}", previous)):
        raise ValueError("Invalid C1 reference parent")
    source = manifest.get("source")
    if not isinstance(source, dict):
        raise ValueError("Missing C1 reference source")
    if source.get("kind") == "c1-release":
        if not re.fullmatch(r"a4c-v2-shared-\d{8}T\d{6}Z-[1-9]\d*", str(source.get("tag", ""))):
            raise ValueError("Invalid C1 source release")
    elif source.get("kind") == "ufip-live":
        if not re.fullmatch(r"[1-9]\d*/[1-9]\d*", str(source.get("run", ""))):
            raise ValueError("Invalid C1 live run")
    else:
        raise ValueError("Unknown C1 source kind")
    meta = manifest.get("rotterdam")
    expected = {"provider": "UFIP / Energies et Mobilites",
                "reference_source": "Thomson-Reuters", "unit": "EUR/L",
                "smoothing": "5-day moving average", "series": "Rotterdam Gazole quotation",
                "download_owner": REPO, "single_download": True,
                "value_column": "rotterdam_eur_l", "observed_asset": OBS, "daily_asset": DAILY}
    if not isinstance(meta, dict) or any(meta.get(k) != v for k,v in expected.items()):
        raise ValueError("C1 reference contract mismatch")
    for key, raw in (("observed_sha256", observed_bytes), ("daily_sha256", daily_bytes)):
        if meta.get(key) != sha256(raw).hexdigest():
            raise ValueError("C1 reference checksum mismatch: " + key)
    end = date.fromisoformat(manifest["calendar_through"])
    if end > datetime.now(timezone.utc).date():
        raise ValueError("C1 reference calendar is in the future")
    raw = observed_bytes.decode("utf-8")
    frame = u.observations(raw, end)
    if (manifest.get("first_observed") != u.START.isoformat()
        or manifest.get("last_observed") != frame.date.iloc[-1].isoformat()
        or manifest.get("observation_count") != len(frame)):
        raise ValueError("C1 reference observation metadata mismatch")
    canonical_dates = pd.read_csv(io.StringIO(raw), dtype={"date": str}).date.tolist()
    if canonical_dates != [day.isoformat() for day in frame.date]:
        raise ValueError("C1 reference noncanonical dates")
    daily = pd.read_csv(io.BytesIO(daily_bytes), dtype={"date": str})
    cols = u.COLS + ["rotterdam_observed", "rotterdam_carried"]
    if list(daily.columns) != cols or daily.empty:
        raise ValueError("C1 reference daily schema mismatch")
    for flag in cols[2:]:
        if not pd.api.types.is_bool_dtype(daily[flag]) or daily[flag].isna().any():
            raise ValueError("C1 reference invalid observation flags")
    calculated = u.expand_daily(frame, u.START, end)
    calculated["date"] = calculated.date.astype(str)
    pd.testing.assert_frame_equal(daily, calculated, check_dtype=False, rtol=1e-12, atol=1e-12)
    # Verify the original calibration against C3's own unchanged engine.
    import tempfile
    from pathlib import Path
    from rotterdam_corse_shared_v2 import calibration_2026
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / OBS
        path.write_bytes(observed_bytes)
        if meta.get("corsica_calibration") != calibration_2026(path):
            raise ValueError("C1 reference R2 calibration mismatch")
    return frame


def fetch_snapshot(getter=get_bytes):
    ref = json.loads(getter(REF_URL))
    obj = ref.get("object", {})
    commit = obj.get("sha")
    if (ref.get("ref") != "refs/heads/" + BRANCH or obj.get("type") != "commit"
        or not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}", commit)):
        raise ValueError("Invalid C1 reference commit")
    # Read all three files at exactly the same immutable commit.
    prefix = f"https://raw.githubusercontent.com/{REPO}/{commit}/"
    manifest = json.loads(getter(prefix + MANIFEST))
    frame = validate_snapshot(manifest, getter(prefix + OBS), getter(prefix + DAILY))
    return frame, commit, manifest


def select_reference(target, run, previous, fetcher=fetch_snapshot):
    old = u.verify_cache(previous) if previous is not None else None
    def fallback(reason, errors, commit=None):
        if previous is None or date.fromisoformat(previous["validated_target"]) > target:
            raise ValueError("No compatible validated C3 cache for reference fallback")
        u.check_lag(old, target)
        return old, previous, "cache", errors, {
            "source": "c3-local-cache", "reference_status": reason,
            "reference_commit": commit}
    try:
        full, commit, manifest = fetcher()
    except ReferenceUnavailable as exc:
        return fallback("transport_unavailable", [str(exc)])
    frame = full[full.date <= target].reset_index(drop=True)
    raw = frame.to_csv(index=False, lineterminator="\n")
    new = u.package(raw, target, run)
    frame = u.verify_cache(new)
    if old is not None and date.fromisoformat(previous["validated_target"]) <= target:
        # A stale but well-formed reference may legitimately lag C3's local cache.
        # Missing historical dates inside its coverage or changed values are not
        # transport failures: never silently hide them behind a cache fallback.
        x = old.set_index("date").rotterdam_eur_l
        y = frame.set_index("date").rotterdam_eur_l
        overlap = x.index.intersection(y.index)
        if not x.loc[overlap].eq(y.loc[overlap]).all():
            raise ValueError("C1 reference revises C3 historical observations; review required")
        if not x[x.index <= y.index.max()].index.isin(y.index).all():
            raise ValueError("C1 reference lost C3 historical dates")
        if x.index.max() > y.index.max():
            if not y.index.isin(x.index).all():
                raise ValueError("C1 reference and C3 cache diverge; review required")
            return fallback("reference_behind_cache", [], commit)
    u.check_lag(frame,target)
    new["reference_commit"] = commit
    new["reference_source"] = manifest["source"]
    return frame,new,"fresh",[],{"source":"c1-reference","reference_status":"validated",
        "reference_commit":commit,"reference_last_observed":manifest["last_observed"],
        "reference_observation_count":manifest["observation_count"]}
