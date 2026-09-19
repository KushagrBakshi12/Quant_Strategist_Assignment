from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pandas as pd
import pytest

from rebuild_data import required_raw_dates
from src.brindco_wheel.acquisition import (
    acquire_dates,
    acquire_flat_cash_dates,
    acquire_flat_fo_dates,
    cash_url,
    flat_cash_url,
    fo_url,
    normalize_cash,
    normalize_fo,
    read_payload,
    validate_flat_cash,
    validate_flat_fo,
)


def test_cash_url_boundaries():
    cases = {
        "2020-01-02": (
            "sec_bhavdata_full_02012020.csv",
            "https://archives.nseindia.com/products/content/sec_bhavdata_full_02012020.csv",
            "legacy",
        ),
        "2024-07-05": (
            "sec_bhavdata_full_05072024.csv",
            "https://archives.nseindia.com/products/content/sec_bhavdata_full_05072024.csv",
            "legacy",
        ),
        "2024-07-08": (
            "BhavCopy_NSE_CM_0_0_0_20240708_F_0000.csv.zip",
            "https://archives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_20240708_F_0000.csv.zip",
            "udiff",
        ),
        "2026-06-30": (
            "BhavCopy_NSE_CM_0_0_0_20260630_F_0000.csv.zip",
            "https://archives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_20260630_F_0000.csv.zip",
            "udiff",
        ),
    }
    for date, (name, url, fmt) in cases.items():
        assert cash_url(date) == (url, name, fmt)


def test_fo_url_boundaries():
    assert fo_url("2020-01-02") == (
        "https://archives.nseindia.com/content/historical/DERIVATIVES/2020/JAN/fo02JAN2020bhav.csv.zip",
        "fo02JAN2020bhav.csv.zip",
        "legacy",
    )
    assert fo_url("2024-07-05")[1] == "fo05JUL2024bhav.csv.zip"
    assert fo_url("2024-07-08") == (
        "https://nsearchives.nseindia.com/content/fo/BhavCopy_NSE_FO_0_0_0_20240708_F_0000.csv.zip",
        "BhavCopy_NSE_FO_0_0_0_20240708_F_0000.csv.zip",
        "udiff",
    )


def test_cached_raw_transition_files():
    root = Path(__file__).resolve().parents[1] / "data/raw"
    for kind, normalizer, builder in [
        ("cash", normalize_cash, cash_url),
        ("fo", normalize_fo, fo_url),
    ]:
        for date in ["2020-01-02", "2024-07-08"]:
            name = builder(date)[1]
            path = root / kind / date[:4] / name
            if path.exists():
                result = normalizer(read_payload(path, kind), date)
                assert len(result) > 0
                assert str(result.trade_date.iloc[0].date()) == date


def _flat_cash_payload(date):
    d = pd.Timestamp(date)
    if d < pd.Timestamp("2024-07-08"):
        csv = f"TIMESTAMP,SYMBOL,SERIES,OPEN,HIGH,LOW,CLOSE,TOTTRDQTY,TOTTRDVAL\n{d:%d-%b-%Y},ABC,EQ,10,11,9,10,100,1000\n"
        name = f"cm{d:%d%b%Y}bhav.csv"
    else:
        csv = f"TradDt,TckrSymb,SctySrs,OpnPric,HghPric,LwPric,ClsPric,TtlTradgVol,TtlTrfVal\n{d:%Y-%m-%d},ABC,EQ,10,11,9,10,100,1000\n"
        name = "BhavCopy_NSE_CM.csv"
    out = BytesIO()
    with ZipFile(out, "w") as z:
        z.writestr(name, csv)
    return out.getvalue()


@pytest.mark.parametrize(
    "dates",
    [["2023-06-14", "2023-06-15", "2023-06-16"], ["2024-07-08", "2024-07-09", "2024-07-10"]],
)
def test_flat_cash_missing_required_date_detected_with_existing_neighbors(tmp_path, dates):
    root = tmp_path / "raw/cash"
    root.mkdir(parents=True)
    for date in (dates[0], dates[2]):
        (root / f"cash_{pd.Timestamp(date):%Y%m%d}.zip").write_bytes(_flat_cash_payload(date))
    calendar = pd.DataFrame({"date": pd.to_datetime(dates)})
    required = required_raw_dates(calendar, pd.Timestamp(dates[0]), pd.Timestamp(dates[-1]))
    with pytest.raises(FileNotFoundError, match=dates[1]):
        acquire_flat_cash_dates(required, root, tmp_path / "manifest.csv", download=False)


@pytest.mark.parametrize("date", ["2023-06-15", "2024-07-09"])
def test_flat_cash_recovery_uses_regime_url_and_validates_date(tmp_path, monkeypatch, date):
    from src.brindco_wheel import acquisition

    class Response:
        content = _flat_cash_payload(date)

        def raise_for_status(self):
            pass

    class Client:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def get(self, url, timeout):
            assert url == flat_cash_url(date)[0]
            return Response()

    monkeypatch.setattr(acquisition, "session", lambda: Client())
    root = tmp_path / "raw/cash"
    result = acquire_flat_cash_dates([date], root, tmp_path / "manifest.csv")
    path = root / f"cash_{pd.Timestamp(date):%Y%m%d}.zip"
    assert result.status.tolist() == ["downloaded"]
    assert path.exists()
    assert len(validate_flat_cash(path.read_bytes(), date)) == 1
    assert pd.read_csv(tmp_path / "manifest.csv").validation.tolist() == ["valid"]


def test_flat_cash_rejects_wrong_internal_trade_date():
    with pytest.raises(ValueError, match="date mismatch"):
        validate_flat_cash(_flat_cash_payload("2023-06-14"), "2023-06-15")


@pytest.mark.parametrize(
    "kind,date",
    [("cash", "2023-06-15"), ("fo", "2023-06-15"), ("cash", "2024-07-09"), ("fo", "2024-07-09")],
)
def test_year_raw_detection_uses_required_calendar_not_stale_manifest(tmp_path, kind, date):
    # A stale manifest contains no entry for the required session.
    (tmp_path / "old_manifest.csv").write_text("date,status\n")
    calendar = pd.DataFrame({"date": [pd.Timestamp(date)]})
    required = required_raw_dates(calendar, pd.Timestamp(date), pd.Timestamp(date))
    with pytest.raises(FileNotFoundError, match=date):
        acquire_dates(
            kind, required, tmp_path / "raw", tmp_path / "rebuild_manifest.csv", download=False
        )


def test_frozen_raw_calendar_requires_2023_06_15():
    calendar = pd.read_csv(
        Path(__file__).resolve().parents[1] / "data/metadata/required_raw_sessions.csv"
    )
    dates = required_raw_dates(calendar, pd.Timestamp("2023-06-14"), pd.Timestamp("2023-06-16"))
    assert dates.strftime("%Y-%m-%d").tolist() == ["2023-06-14", "2023-06-15", "2023-06-16"]


def _flat_fo_payload(date):
    d = pd.Timestamp(date)
    expiry = d + pd.Timedelta(days=28)
    if d < pd.Timestamp("2024-07-08"):
        csv = (
            "TIMESTAMP,INSTRUMENT,SYMBOL,EXPIRY_DT,STRIKE_PR,OPTION_TYP,OPEN,HIGH,LOW,CLOSE,SETTLE_PR,CONTRACTS,VAL_INLAKH,OPEN_INT,CHG_IN_OI\n"
            f"{d:%d-%b-%Y},OPTSTK,ABC,{expiry:%d-%b-%Y},100,CE,10,11,9,10,10,20,2,100,5\n"
        )
    else:
        csv = (
            "TradDt,FinInstrmTp,TckrSymb,XpryDt,StrkPric,OptnTp,OpnPric,HghPric,LwPric,ClsPric,SttlmPric,TtlTradgVol,TtlTrfVal,OpnIntrst,ChngInOpnIntrst\n"
            f"{d:%Y-%m-%d},STO,ABC,{expiry:%Y-%m-%d},100,CE,10,11,9,10,10,20,200000,100,5\n"
        )
    out = BytesIO()
    with ZipFile(out, "w") as z:
        z.writestr("fo.csv", csv)
    return out.getvalue()


@pytest.mark.parametrize("date", ["2023-06-15", "2024-07-09"])
def test_flat_fo_missing_date_ignores_year_cache_and_stale_manifest(tmp_path, date):
    d = pd.Timestamp(date)
    root = tmp_path / "raw/fo"
    root.mkdir(parents=True)
    year = root / str(d.year) / fo_url(date)[1]
    year.parent.mkdir(parents=True)
    year.write_bytes(_flat_fo_payload(date))
    (tmp_path / "stale_manifest.csv").write_text(f"date,status\n{date},exists\n")
    with pytest.raises(FileNotFoundError, match=date):
        acquire_flat_fo_dates([date], root, tmp_path / "rebuild_manifest.csv", download=False)


@pytest.mark.parametrize("date", ["2023-06-15", "2024-07-09"])
def test_flat_fo_downloads_only_missing_date_by_correct_route(tmp_path, monkeypatch, date):
    from src.brindco_wheel import acquisition

    requested = []

    class Response:
        content = _flat_fo_payload(date)

        def raise_for_status(self):
            pass

    class Client:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def get(self, url, timeout):
            requested.append(url)
            return Response()

    monkeypatch.setattr(acquisition, "session", lambda: Client())
    root = tmp_path / "raw/fo"
    result = acquire_flat_fo_dates([date], root, tmp_path / "manifest.csv")
    path = root / f"fo_{pd.Timestamp(date):%Y%m%d}.zip"
    assert requested == [fo_url(date)[0]]
    assert result.status.tolist() == ["downloaded"]
    assert len(validate_flat_fo(path.read_bytes(), date)) == 1


@pytest.mark.parametrize("date", ["2023-06-15", "2024-07-09"])
def test_flat_fo_rejects_corrupt_or_wrong_date(tmp_path, date):
    with pytest.raises(ValueError, match="ZIP"):
        validate_flat_fo(b"not a zip", date)
    wrong = str((pd.Timestamp(date) - pd.Timedelta(days=1)).date())
    with pytest.raises(ValueError, match="date mismatch"):
        validate_flat_fo(_flat_fo_payload(wrong), date)
    root = tmp_path / "raw/fo"
    root.mkdir(parents=True)
    (root / f"fo_{pd.Timestamp(date):%Y%m%d}.zip").write_bytes(_flat_fo_payload(wrong))
    with pytest.raises(FileNotFoundError, match=date):
        acquire_flat_fo_dates([date], root, tmp_path / "manifest.csv", download=False)
