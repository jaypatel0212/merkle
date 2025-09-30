import gspread
from google.oauth2.service_account import Credentials
import pandas as pd

SOURCE_SHEET_ID = "1tLwkUKwb3WHzK9Ibo3NTb_1iwR1Icz_UM2pyGUhtUX4"
CREDENTIALS_PATH = r"C:\\Users\\jaypa\\Downloads\\tool-473305-beb87ce2a9f4.json"
MERGED_TAB = "Merkle Data"

PROTOCOLS = [
    "Sushi", "Steer", "IndexCoop", "Contago", "Lido",
    "Covenant", "Compound", "Beefy", "Bedrock", "Threshold",
]


def connect():
    scope = [
        'https://www.googleapis.com/auth/spreadsheets',
        'https://www.googleapis.com/auth/drive',
    ]
    creds = Credentials.from_service_account_file(CREDENTIALS_PATH, scopes=scope)
    return gspread.authorize(creds)


def read_df(ss, title):
    ws = ss.worksheet(title)
    return pd.DataFrame(ws.get_all_records())


def normalize(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    rename_map = {}
    for col in list(df.columns):
        norm = col.strip().lower().replace("  ", " ")
        if norm == "campaign id": rename_map[col] = "Campaign ID"
        elif norm == "creator": rename_map[col] = "Creator"
        elif norm == "recipient": rename_map[col] = "Recipient"
        elif norm == "claimed amount": rename_map[col] = "Value"  # map to final name for verification
    if rename_map:
        df = df.rename(columns=rename_map)
    return df


def main():
    gc = connect()
    ss = gc.open_by_key(SOURCE_SHEET_ID)

    # Compute per-protocol claimed rows count (post-normalization requirements)
    per_protocol = {}
    total_expected = 0

    for protocol in PROTOCOLS:
        claimed_title = f"{protocol} Claimed Data"
        try:
            df_claimed = normalize(read_df(ss, claimed_title))
        except Exception:
            per_protocol[protocol] = 0
            continue

        # Only count rows that have Recipient, Value, and Campaign ID
        required = ["Recipient", "Value", "Campaign ID"]
        missing = [c for c in required if c not in df_claimed.columns]
        if missing:
            per_protocol[protocol] = 0
            continue

        # Coerce numeric
        vals = pd.to_numeric(df_claimed["Value"], errors="coerce")
        recips = df_claimed["Recipient"].astype(str).str.strip()
        cids = df_claimed["Campaign ID"].astype(str).str.strip()

        valid_mask = recips.ne("") & cids.ne("") & vals.notna()
        count = int(valid_mask.sum())
        per_protocol[protocol] = count
        total_expected += count

    # Read merged tab
    merged = read_df(ss, MERGED_TAB)
    merged_expected_headers = ["to_address", "Value", "Campaign ID", "Creator"]

    header_ok = all(col in merged.columns for col in merged_expected_headers)
    merged_rows = len(merged)

    # Data quality checks
    to_addr = merged.get("to_address", pd.Series(dtype=str)).astype(str).str.strip()
    values = pd.to_numeric(merged.get("Value", pd.Series(dtype=float)), errors="coerce")
    cids = merged.get("Campaign ID", pd.Series(dtype=str)).astype(str).str.strip()

    null_to_addr = int((to_addr == "").sum())
    null_values = int(values.isna().sum())
    null_cids = int((cids == "").sum())

    print("Per-protocol valid claimed rows:")
    for k, v in per_protocol.items():
        print(f"  - {k}: {v}")

    print(f"\nSum of protocol rows: {total_expected}")
    print(f"Merged sheet rows: {merged_rows}")
    print(f"Headers OK: {header_ok}")

    print("\nData quality checks (counts):")
    print(f"  Empty to_address: {null_to_addr}")
    print(f"  Non-numeric Value: {null_values}")
    print(f"  Empty Campaign ID: {null_cids}")

    ok = (total_expected == merged_rows) and header_ok and (null_to_addr == 0) and (null_values == 0) and (null_cids == 0)
    print(f"\nVerification result: {'PASS' if ok else 'CHECK'}")


if __name__ == "__main__":
    main()
