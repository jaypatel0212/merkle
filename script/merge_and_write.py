import gspread
from google.oauth2.service_account import Credentials
import pandas as pd
from typing import Dict, List
import math

SOURCE_SHEET_ID = "1tLwkUKwb3WHzK9Ibo3NTb_1iwR1Icz_UM2pyGUhtUX4"
CREDENTIALS_PATH = r"C:\Users\jaypa\Downloads\tool-473305-beb87ce2a9f4.json"
NEW_SHEET_NAME = "Merkle Data"

PROTOCOLS = [
    "Sushi", "Steer", "IndexCoop", "Contago", "Lido",
    "Covenant", "Compound", "Beefy", "Bedrock", "Threshold",
]


def connect_client() -> gspread.Client:
    scope = [
        'https://www.googleapis.com/auth/spreadsheets',
        'https://www.googleapis.com/auth/drive',
    ]
    creds = Credentials.from_service_account_file(CREDENTIALS_PATH, scopes=scope)
    return gspread.authorize(creds)


def read_sheet_as_df(spreadsheet: gspread.Spreadsheet, worksheet_name: str) -> pd.DataFrame:
    try:
        ws = spreadsheet.worksheet(worksheet_name)
        records = ws.get_all_records()
        return pd.DataFrame(records)
    except Exception as e:
        print(f"⚠️ Could not read worksheet '{worksheet_name}': {e}")
        return pd.DataFrame()


def build_merged_dataframe(spreadsheet: gspread.Spreadsheet) -> pd.DataFrame:
    merged_frames: List[pd.DataFrame] = []

    for protocol in PROTOCOLS:
        campaigns_ws = f"{protocol} Campaigns"
        claimed_ws = f"{protocol} Claimed Data"

        campaigns_df = read_sheet_as_df(spreadsheet, campaigns_ws)
        claimed_df = read_sheet_as_df(spreadsheet, claimed_ws)

        if claimed_df.empty:
            print(f"⚠️ Skipping {protocol}: no claimed data")
            continue

        # Ensure required columns exist; if not, normalize probable header variants
        def normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
            rename_map = {}
            for col in list(df.columns):
                norm = col.strip().lower().replace("  ", " ").replace("\u00a0", " ")
                if norm == "campaign id":
                    rename_map[col] = "Campaign ID"
                elif norm == "creator":
                    rename_map[col] = "Creator"
                elif norm == "recipient":
                    rename_map[col] = "Recipient"
                elif norm == "claimed amount":
                    rename_map[col] = "Claimed Amount"
            if rename_map:
                df = df.rename(columns=rename_map)
            return df

        campaigns_df = normalize_columns(campaigns_df)
        claimed_df = normalize_columns(claimed_df)

        missing_in_campaigns = set(["Campaign ID", "Creator"]) - set(campaigns_df.columns)
        if missing_in_campaigns:
            print(f"⚠️ {protocol} campaigns missing columns: {missing_in_campaigns}. Proceeding with available data.")

        missing_in_claimed = set(["Recipient", "Claimed Amount", "Campaign ID"]) - set(claimed_df.columns)
        if missing_in_claimed:
            print(f"⚠️ {protocol} claimed data missing columns: {missing_in_claimed}. Skipping protocol.")
            continue

        # Merge on Campaign ID (left join from claimed to campaigns to fetch Creator)
        right_subset = campaigns_df[[c for c in ["Campaign ID", "Creator"] if c in campaigns_df.columns]].drop_duplicates()
        merged = claimed_df.merge(right_subset, on="Campaign ID", how="left")

        # Select and rename columns
        selected = merged[["Recipient", "Claimed Amount", "Campaign ID"] + (["Creator"] if "Creator" in merged.columns else [])].copy()
        rename_map = {"Recipient": "to_address", "Claimed Amount": "Value"}
        selected = selected.rename(columns=rename_map)

        # Ensure required output columns exist
        if "Creator" not in selected.columns:
            selected["Creator"] = ""

        # Reorder columns
        selected = selected[["to_address", "Value", "Campaign ID", "Creator"]]

        merged_frames.append(selected)
        print(f"✅ Merged {protocol}: {len(selected)} rows")

    if not merged_frames:
        print("❌ No data merged. Check inputs.")
        return pd.DataFrame(columns=["to_address", "Value", "Campaign ID", "Creator"])

    result = pd.concat(merged_frames, ignore_index=True)

    # Clean data types
    result["to_address"] = result["to_address"].astype(str).str.strip()
    try:
        result["Value"] = pd.to_numeric(result["Value"], errors="coerce")
    except Exception:
        pass
    result["Campaign ID"] = result["Campaign ID"].astype(str)
    result["Creator"] = result["Creator"].astype(str)

    print(f"\n📦 Final merged rows: {len(result)}")
    return result


def write_to_existing_spreadsheet(source_spread: gspread.Spreadsheet, df: pd.DataFrame, worksheet_title: str) -> str:
    # Create or clear a worksheet within the existing spreadsheet
    try:
        try:
            ws = source_spread.worksheet(worksheet_title)
            ws.clear()
        except gspread.exceptions.WorksheetNotFound:
            ws = source_spread.add_worksheet(title=worksheet_title, rows=str(len(df) + 10), cols=str(len(df.columns) + 2))

        headers = list(df.columns)
        values = [headers] + df.values.tolist()

        chunk_size = 10000
        total_rows = len(values)
        num_chunks = math.ceil(total_rows / chunk_size)

        for i in range(num_chunks):
            start = i * chunk_size
            end = min((i + 1) * chunk_size, total_rows)
            chunk = values[start:end]
            if i == 0:
                cell_range = gspread.utils.rowcol_to_a1(1, 1) + ":" + gspread.utils.rowcol_to_a1(len(chunk), len(headers))
                ws.update(cell_range, chunk, value_input_option="RAW")
            else:
                ws.append_rows(chunk, value_input_option="RAW")
            print(f"⬆️ Wrote rows {start + 1}-{end} of {total_rows} to existing spreadsheet")
        return ws.url
    except Exception as e:
        print(f"❌ Failed writing to existing spreadsheet worksheet: {e}")
        return ""


def create_and_write_new_sheet(client: gspread.Client, df: pd.DataFrame) -> gspread.Spreadsheet:
    # Create new spreadsheet
    new_spread = client.create(NEW_SHEET_NAME)
    ws = new_spread.sheet1
    ws.update_title("Merged Data")

    headers = list(df.columns)
    values = [headers] + df.values.tolist()

    chunk_size = 10000
    total_rows = len(values)
    num_chunks = math.ceil(total_rows / chunk_size)

    for i in range(num_chunks):
        start = i * chunk_size
        end = min((i + 1) * chunk_size, total_rows)
        chunk = values[start:end]
        num_cols = len(headers)
        if i == 0:
            cell_range = gspread.utils.rowcol_to_a1(1, 1) + ":" + gspread.utils.rowcol_to_a1(len(chunk), num_cols)
            ws.update(cell_range, chunk, value_input_option="RAW")
        else:
            ws.append_rows(chunk, value_input_option="RAW")
        print(f"⬆️ Wrote rows {start + 1}-{end} of {total_rows}")

    print(f"✅ Created sheet '{NEW_SHEET_NAME}' at: {new_spread.url}")
    return new_spread


def main():
    print("🚀 Merging protocol sheets and creating 'Merkle Data'")
    client = connect_client()
    source = client.open_by_key(SOURCE_SHEET_ID)

    merged_df = build_merged_dataframe(source)
    if merged_df.empty:
        return

    # Try to create a new spreadsheet; if Drive API disabled, fall back to writing into existing spreadsheet
    try:
        new_spread = create_and_write_new_sheet(client, merged_df)
        print(new_spread.url)
    except Exception as e:
        print(f"⚠️ Could not create new spreadsheet (likely Drive API disabled). Falling back to writing into the existing spreadsheet. Error: {e}")
        url = write_to_existing_spreadsheet(source, merged_df, worksheet_title=NEW_SHEET_NAME)
        if url:
            print(f"✅ Wrote merged data to existing spreadsheet tab '{NEW_SHEET_NAME}': {url}")
        else:
            print("❌ Failed to write merged data. Please enable Drive API or share more permissions.")


if __name__ == "__main__":
    main()
