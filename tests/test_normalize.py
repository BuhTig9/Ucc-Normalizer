import json
import os
from io import StringIO

import pandas as pd
import pytest
from click.testing import CliRunner

from ucc_normalizer.normalize import normalize_dataframe
from ucc_normalizer.cli import cli


def test_normalization_and_suffix_stripping():
    data = pd.DataFrame({
        'debtor': ['Acme Inc.', 'Beta LLC', 'Gamma Co.'],
        'address': ['123 Main St.', '456 Elm Rd.', '789 Pine Ave.'],
        'city': ['Berkeley', 'Oakland', 'San Francisco'],
        'state': ['California', 'CA', 'California'],
        'filing_date': ['2024-01-15', '2024/02/01', 'March 5, 2024'],
        'phone': ['(123) 456-7890', '555-1234', '']
    })
    normalized, report = normalize_dataframe(data, threshold=100)
    # No deduplication since threshold is 100
    assert len(normalized) == 3
    # Check that names are lower‑cased and suffixes removed
    assert normalized.loc[0, 'debtor'] == 'acme'
    assert normalized.loc[1, 'debtor'] == 'beta'
    assert normalized.loc[2, 'debtor'] == 'gamma'
    # Check state conversion
    assert normalized.loc[0, 'state'] == 'CA'
    assert normalized.loc[2, 'state'] == 'CA'
    # Check date parsing
    assert normalized.loc[1, 'filing_date'] == '2024-02-01'
    assert normalized.loc[2, 'filing_date'] == '2024-03-05'
    # Check phone normalization
    assert normalized.loc[0, 'phone'] == '1234567890'
    assert normalized.loc[1, 'phone'] == '5551234'


def test_deduplication_keeps_most_recent():
    # Two records with same debtor/address but different filing_date
    data = pd.DataFrame({
        'debtor': ['Acme Inc.', 'ACME INC'],
        'address': ['123 Main St.', '123 MAIN STREET'],
        'city': ['Berkeley', 'Berkeley'],
        'state': ['California', 'CA'],
        'filing_date': ['2024-01-15', '2024-02-01'],
        'phone': ['(123) 456-7890', '123.456.7890']
    })
    normalized, report = normalize_dataframe(data, threshold=90)
    # Should collapse to one record
    assert len(normalized) == 1
    # The surviving record should be the newer one (2024-02-01)
    assert normalized.iloc[0]['filing_date'] == '2024-02-01'
    # Report should indicate merge
    assert len(report) == 1
    merge = report[0]
    # The survivor row id should be 1 (second row)
    assert merge['survivor'] == 1


def test_cli_normalize(tmp_path):
    # Write a small CSV similar to the sample
    csv_path = tmp_path / 'input.csv'
    csv_content = """debtor,address,city,state,filing_date,phone
Acme Inc.,123 Main St.,Berkeley,California,2024-01-15,(123) 456-7890
ACME INC,123 MAIN STREET,Berkeley,CA,2024-02-01,123.456.7890
"""
    csv_path.write_text(csv_content)
    out_path = tmp_path / 'normalized.csv'
    report_path = tmp_path / 'report.json'
    runner = CliRunner()
    result = runner.invoke(cli, ['normalize', str(csv_path), '--out', str(out_path), '--report', str(report_path), '--threshold', '90'])
    assert result.exit_code == 0
    # Check that the output file exists and has one row
    assert out_path.exists()
    df = pd.read_csv(out_path)
    assert len(df) == 1
    # Check report file
    assert report_path.exists()
    report = json.loads(report_path.read_text())
    assert len(report) == 1