"""Core normalization and deduplication logic for UCC filings.

The :func:`normalize_dataframe` function accepts a pandas ``DataFrame``
containing UCC filing records and returns a new DataFrame with all
fields normalized and duplicates removed.  A companion report records
which rows were merged together and which record was retained.

Normalization steps:

* Trim whitespace and convert debtor, address and city fields to lowercase.
* Strip common legal suffixes from debtor names (Inc, LLC, Co., Ltd., etc.).
* Convert state names to USPS two‑letter codes; ensure codes are uppercase.
* Parse ``filing_date`` into ISO ``YYYY‑MM‑DD`` format.
* Remove all non‑numeric characters from ``phone`` numbers.

Deduplication uses fuzzy matching on the concatenation of debtor,
address, city and state.  If the similarity score (token set ratio)
exceeds the ``threshold`` then the records are considered duplicates.
When duplicates are found the record with the most recent filing date
is retained.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import re
from typing import Iterable, List, Tuple, Dict, Any

import pandas as pd
from dateutil import parser
from rapidfuzz import fuzz

# Precompiled regex to match common legal suffixes at word boundaries.  The
# pattern is case insensitive and matches optional periods and commas.  See
# README.md for a list of the suffixes removed.
_LEGAL_SUFFIX_RE = re.compile(
    r"\b(inc|inc\.|llc|llc\.|co\.|co|corp|corporation|ltd|ltd\.|plc|lp|llp|llp\.|pc|pc\.)\b",
    re.IGNORECASE,
)

# Mapping of common state names to their USPS two‑letter codes.  Only a
# handful of names are included here; missing states will simply be
# upper‑cased and assumed to already be codes.
_STATE_MAP: Dict[str, str] = {
    'alabama': 'AL',
    'alaska': 'AK',
    'arizona': 'AZ',
    'arkansas': 'AR',
    'california': 'CA',
    'colorado': 'CO',
    'connecticut': 'CT',
    'delaware': 'DE',
    'district of columbia': 'DC',
    'florida': 'FL',
    'georgia': 'GA',
    'hawaii': 'HI',
    'idaho': 'ID',
    'illinois': 'IL',
    'indiana': 'IN',
    'iowa': 'IA',
    'kansas': 'KS',
    'kentucky': 'KY',
    'louisiana': 'LA',
    'maine': 'ME',
    'maryland': 'MD',
    'massachusetts': 'MA',
    'michigan': 'MI',
    'minnesota': 'MN',
    'mississippi': 'MS',
    'missouri': 'MO',
    'montana': 'MT',
    'nebraska': 'NE',
    'nevada': 'NV',
    'new hampshire': 'NH',
    'new jersey': 'NJ',
    'new mexico': 'NM',
    'new york': 'NY',
    'north carolina': 'NC',
    'north dakota': 'ND',
    'ohio': 'OH',
    'oklahoma': 'OK',
    'oregon': 'OR',
    'pennsylvania': 'PA',
    'rhode island': 'RI',
    'south carolina': 'SC',
    'south dakota': 'SD',
    'tennessee': 'TN',
    'texas': 'TX',
    'utah': 'UT',
    'vermont': 'VT',
    'virginia': 'VA',
    'washington': 'WA',
    'west virginia': 'WV',
    'wisconsin': 'WI',
    'wyoming': 'WY'
}


def _normalize_name(name: str) -> str:
    """Normalize a debtor name by lower‑casing, trimming and removing legal suffixes."""
    if not isinstance(name, str):
        return ''
    n = name.strip().lower()
    # Remove punctuation commas/periods used in names
    n = re.sub(r'[.,]', '', n)
    # Remove legal suffixes
    n = _LEGAL_SUFFIX_RE.sub('', n)
    # Collapse multiple spaces
    n = re.sub(r'\s+', ' ', n)
    return n.strip()


def _normalize_address_field(value: str) -> str:
    """Normalize address, city and similar fields by trimming and lower‑casing."""
    if not isinstance(value, str):
        return ''
    return re.sub(r'\s+', ' ', value.strip().lower())


def _normalize_state(value: str) -> str:
    """Normalize a state value to its USPS two‑letter abbreviation."""
    if not isinstance(value, str):
        return ''
    v = value.strip().lower()
    # If value is spelled out convert via mapping
    return _STATE_MAP.get(v, v.upper())


def _normalize_date(value: str) -> str:
    """Normalize a date string to ISO YYYY‑MM‑DD.  Invalid dates return an empty string."""
    if not isinstance(value, str) or not value.strip():
        return ''
    try:
        dt = parser.parse(value, dayfirst=False, yearfirst=False)
        return dt.date().isoformat()
    except Exception:
        return ''


def _normalize_phone(value: str) -> str:
    """Strip all non‑digit characters from a phone number."""
    if not isinstance(value, str):
        return ''
    digits = re.sub(r'\D+', '', value)
    return digits


@dataclass
class NormalizedRecord:
    row_id: int
    debtor: str
    address: str
    city: str
    state: str
    filing_date: str
    phone: str
    raw_filing_date: datetime
    key: str


def _build_normalized_records(df: pd.DataFrame) -> List[NormalizedRecord]:
    records: List[NormalizedRecord] = []
    for idx, row in df.iterrows():
        debtor_norm = _normalize_name(row.get('debtor', ''))
        addr_norm = _normalize_address_field(row.get('address', ''))
        city_norm = _normalize_address_field(row.get('city', ''))
        state_norm = _normalize_state(row.get('state', ''))
        filing_date_iso = _normalize_date(row.get('filing_date', ''))
        # parse raw date for sorting; invalid date becomes distant past
        try:
            raw_date = parser.parse(filing_date_iso).date()
        except Exception:
            raw_date = datetime.fromtimestamp(0).date()
        phone_norm = _normalize_phone(row.get('phone', ''))
        key = f"{debtor_norm} {addr_norm} {city_norm} {state_norm}".strip()
        records.append(
            NormalizedRecord(
                row_id=idx,
                debtor=debtor_norm,
                address=addr_norm,
                city=city_norm,
                state=state_norm,
                filing_date=filing_date_iso,
                phone=phone_norm,
                raw_filing_date=datetime.combine(raw_date, datetime.min.time()),
                key=key,
            )
        )
    return records


def normalize_dataframe(df: pd.DataFrame, threshold: int = 90) -> Tuple[pd.DataFrame, List[Dict[str, Any]]]:
    """Normalize and dedupe a DataFrame of UCC filings.

    Parameters
    ----------
    df : pandas.DataFrame
        Input data frame containing columns ``debtor``, ``address``, ``city``, ``state``, ``filing_date`` and optional ``phone``.
    threshold : int
        Similarity threshold (0‑100) for fuzzy deduplication.  Higher values make deduplication stricter.

    Returns
    -------
    normalized_df : pandas.DataFrame
        A new DataFrame with the same columns as input but normalized and deduped.
    report : list of dict
        A list describing merged pairs.  Each entry has keys ``a`` (loser row id), ``b`` (winner row id), ``score`` and ``survivor``.
    """
    if df.empty:
        return df.copy(), []
    # Ensure a stable integer index for row ids
    df = df.reset_index(drop=True)
    records = _build_normalized_records(df)
    survivors: List[NormalizedRecord] = []
    report: List[Dict[str, Any]] = []
    for rec in records:
        found_duplicate = False
        for surv in survivors:
            score = fuzz.token_set_ratio(rec.key, surv.key)
            if score >= threshold:
                # Duplicate found; decide which record to keep
                if rec.raw_filing_date > surv.raw_filing_date:
                    # Current record is newer; replace survivor
                    report.append({
                        'a': surv.row_id,
                        'b': rec.row_id,
                        'score': score,
                        'survivor': rec.row_id
                    })
                    survivors.remove(surv)
                    survivors.append(rec)
                else:
                    report.append({
                        'a': rec.row_id,
                        'b': surv.row_id,
                        'score': score,
                        'survivor': surv.row_id
                    })
                found_duplicate = True
                break
        if not found_duplicate:
            survivors.append(rec)
    # Convert survivors back to DataFrame.  Preserve original columns but use normalized values.
    # We'll align the order with the input DataFrame columns.
    normalized_rows = []
    for rec in survivors:
        row_dict = {
            'debtor': rec.debtor,
            'address': rec.address,
            'city': rec.city,
            'state': rec.state,
            'filing_date': rec.filing_date,
            'phone': rec.phone
        }
        normalized_rows.append(row_dict)
    normalized_df = pd.DataFrame(normalized_rows)
    return normalized_df.reset_index(drop=True), report


def normalize_csv(path: str, out: str, report_path: str | None = None, threshold: int = 90) -> None:
    """Normalize and dedupe a CSV file in place.

    Parameters
    ----------
    path : str
        Path to the input CSV file.
    out : str
        Path where the normalized CSV should be written.
    report_path : str or None
        If provided, a JSON report of merged pairs will be written here.
    threshold : int
        Similarity threshold (0‑100) for deduplication.
    """
    df = pd.read_csv(path)
    normalized_df, report = normalize_dataframe(df, threshold=threshold)
    normalized_df.to_csv(out, index=False)
    if report_path:
        import json
        with open(report_path, 'w', encoding='utf-8') as f:
            json.dump(report, f, indent=2)