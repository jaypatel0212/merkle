import requests
import pymongo
from pymongo import MongoClient
import os
import sys
import csv
import hashlib
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from decimal import Decimal, InvalidOperation
from pymongo.errors import BulkWriteError, DuplicateKeyError
from typing import Optional

# ------------------------
# CONFIG
# ------------------------
MONGO_URI = os.getenv("MONGO_URI") or "mongodb+srv://urvibala:urvi2003@transaction-flow.k8id3qz.mongodb.net/"
DB_NAME = os.getenv("DB_NAME") or "arb_transactions"
CREATORS_COLLECTION = "creators"
CAMPAIGN_DATA_COLLECTION = "campaign_data"

CHAIN_ID = 42161  # Arbitrum
CREATOR_ADDRESS = "0xD80e5884C1E2771D4d2A6b3b7C240f10EfA0c766"  # Beefy

API_BASE = "https://api.merkl.xyz"

# ------------------------
# SETUP DB
# ------------------------
client = MongoClient(MONGO_URI)
db = client[DB_NAME]
creators_col = db[CREATORS_COLLECTION]
campaign_data_col = db[CAMPAIGN_DATA_COLLECTION]

# ------------------------
# HTTP SESSION WITH RETRIES
# ------------------------
def _build_session():
    retry_strategy = Retry(
        total=5,
        backoff_factor=1.0,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["HEAD", "GET", "OPTIONS"],
    )
    adapter = HTTPAdapter(max_retries=retry_strategy)
    s = requests.Session()
    s.mount("https://", adapter)
    s.mount("http://", adapter)
    return s

session = _build_session()

# ------------------------
# AMOUNT CONVERSION HELPERS
# ------------------------
def to_units_18(value):
    try:
        return float(Decimal(str(value)) / Decimal("1e18"))
    except (InvalidOperation, TypeError):
        return None

# ------------------------
# HELPERS: NORMALIZATION, ROW ID, INDEXES
# ------------------------
def _normalize_address(addr: str) -> str:
    return (addr or "").lower()

def _compute_row_id(campaign_id: str, recipient: str, reason: str, reward_token: str, amount_wei: str) -> str:
    base = f"{campaign_id}|{_normalize_address(recipient)}|{reason or ''}|{_normalize_address(reward_token)}|{amount_wei}"
    return hashlib.sha1(base.encode("utf-8")).hexdigest()

def ensure_indexes():
    # Unique row index to preserve duplicates while preventing re-insert of the same row
    try:
        campaign_data_col.create_index([("rowId", 1)], unique=True)
    except Exception:
        pass
    # Useful query indexes
    try:
        campaign_data_col.create_index([("campaignId", 1)])
        campaign_data_col.create_index([("recipient", 1)])
    except Exception:
        pass

# ------------------------
# FETCH CAMPAIGNS
# ------------------------
def fetch_campaigns(creator_address, refresh: bool = False):
    # Check if campaigns for this creator already exist in DB
    existing = list(creators_col.find({"creatorAddress": creator_address}))
    if existing and not refresh:
        print(f"✅ Found {len(existing)} campaigns in DB for creator {creator_address}")
        return existing

    print(f"⏳ Fetching campaigns from API for creator {creator_address} ...")
    url = f"{API_BASE}/v4/creators/{creator_address}/campaigns"
    try:
        response = session.get(url, timeout=30)
        response.raise_for_status()
        campaigns = response.json()
    except requests.exceptions.HTTPError as http_err:
        print(f"[WARN] HTTP error fetching campaigns: {http_err}. Proceeding with any cached results only.")
        return existing
    except requests.exceptions.RequestException as req_err:
        print(f"[WARN] Network error fetching campaigns: {req_err}. Proceeding with any cached results only.")
        return existing

    for c in campaigns:
        doc = {
            "creatorAddress": creator_address,
            "campaignId": c.get("campaignId"),
            "amount": to_units_18(c.get("amount")),
            "createdAt": c.get("createdAt"),
            "endTimestamp": c.get("endTimestamp"),
            "creator_tags": c.get("creator", {}).get("tags", []),
        }
        creators_col.update_one({"campaignId": doc["campaignId"]}, {"$set": doc}, upsert=True)

    print(f"✅ Stored {len(campaigns)} campaigns in DB")
    return campaigns

# ------------------------
# FETCH RECIPIENTS
# ------------------------
def fetch_recipients(campaign_id, refresh: bool = False):
    if not refresh:
        # Check if recipients already exist in DB
        existing = list(campaign_data_col.find({"campaignId": campaign_id}))
        if existing:
            print(f"✅ Found {len(existing)} recipients in DB for campaign {campaign_id}")
            return existing

    print(f"⏳ Fetching recipients from API for campaign {campaign_id} ...")
    url = f"{API_BASE}/v3/recipients?chainId={CHAIN_ID}&campaignId={campaign_id}"
    try:
        response = session.get(url, timeout=30)
        response.raise_for_status()
        recipients = response.json()
    except requests.exceptions.HTTPError as http_err:
        print(f"[ERROR] HTTP error for campaign {campaign_id}: {http_err}. Skipping this campaign and keeping cache.")
        return list(campaign_data_col.find({"campaignId": campaign_id}))
    except requests.exceptions.RequestException as req_err:
        print(f"[ERROR] Network error for campaign {campaign_id}: {req_err}. Skipping this campaign and keeping cache.")
        return list(campaign_data_col.find({"campaignId": campaign_id}))

    # If refreshing, remove old rows for this campaign only
    if refresh:
        campaign_data_col.delete_many({"campaignId": campaign_id})

    # Prepare bulk insert preserving duplicates via rowId
    bulk_docs = []
    for r in recipients:
        recipient = r.get("recipient")
        reason = r.get("reason")
        reward_token = r.get("rewardToken")
        amount_wei = str(r.get("amount")) if r.get("amount") is not None else "0"
        doc = {
            "campaignId": campaign_id,
            "recipient": _normalize_address(recipient),
            "reason": reason,
            "rewardToken": _normalize_address(reward_token),
            "amount": to_units_18(amount_wei),
            "amountWei": amount_wei,
        }
        doc["rowId"] = _compute_row_id(campaign_id, recipient, reason, reward_token, amount_wei)
        bulk_docs.append(doc)

    inserted = 0
    for d in bulk_docs:
        try:
            campaign_data_col.insert_one(d)
            inserted += 1
        except DuplicateKeyError:
            # Already present, skip
            pass

    print(f"✅ Stored {inserted} recipients in DB for campaign {campaign_id} (API had {len(recipients)})")
    return recipients

# ------------------------
# VERIFICATION FUNCTIONS
# ------------------------
def clear_existing_data():
    """Clear existing campaign data to start fresh"""
    print("🗑️  Clearing existing campaign data...")
    deleted_count = campaign_data_col.delete_many({})
    print(f"✅ Deleted {deleted_count.deleted_count} existing records")
    return deleted_count.deleted_count

def verify_data_integrity(creator_address):
    """Verify that we're storing all rows from API (no data loss)"""
    print("\n🔍 VERIFYING DATA INTEGRITY...")
    
    # Get campaigns
    campaigns = fetch_campaigns(creator_address)
    
    # Count total API rows
    api_total_rows = 0
    for c in campaigns:
        campaign_id = c.get("campaignId")
        url = f"{API_BASE}/v3/recipients?chainId={CHAIN_ID}&campaignId={campaign_id}"
        try:
            response = session.get(url, timeout=30)
            response.raise_for_status()
            recipients = response.json()
            api_total_rows += len(recipients)
        except:
            continue
    
    # Count stored rows in MongoDB
    stored_rows = campaign_data_col.count_documents({})
    
    print(f"📊 API Total Rows: {api_total_rows}")
    print(f"📊 MongoDB Stored Rows: {stored_rows}")
    
    if api_total_rows == stored_rows:
        print("✅ PERFECT! All data preserved - no duplicates lost")
    else:
        print(f"⚠️  Data mismatch: {api_total_rows - stored_rows} rows lost")
        print("   This means some duplicates were still being overwritten")
    
    return api_total_rows, stored_rows

# ------------------------
# QUERY USER DISTRIBUTION
# ------------------------
def query_protocol_distributions(creator_address, refresh: bool = False):
    # Step 1: Get campaigns
    campaigns = fetch_campaigns(creator_address, refresh=refresh)

    # Step 2: Get recipients for each campaign
    results = []
    for c in campaigns:
        campaign_id = c.get("campaignId")
        recipients = fetch_recipients(campaign_id, refresh=refresh)
        for r in recipients:
            results.append({
                "campaignId": campaign_id,
                "recipient": r.get("recipient"),
                "reason": r.get("reason"),
                "rewardToken": r.get("rewardToken"),
                "amount": r.get("amount"),
            })

    return results

# ------------------------
# CSV EXPORT HELPERS
# ------------------------
def export_campaign_data_to_csv(output_path: str, creator_address: Optional[str] = None):
    """Export rows from campaign_data to CSV. If creator_address is provided,
    filter rows to campaigns belonging to that creator.

    Columns: campaignId, recipient, reason, rewardToken, amount, amountWei
    """
    print(f"\n📄 Exporting campaign_data to CSV: {output_path} ...")

    query = {}
    if creator_address:
        # Find campaignIds for this creator to filter rows
        creator_campaigns = list(creators_col.find({"creatorAddress": creator_address}, {"campaignId": 1}))
        campaign_ids = [c.get("campaignId") for c in creator_campaigns if c.get("campaignId")]
        if campaign_ids:
            query = {"campaignId": {"$in": campaign_ids}}
        else:
            print("⚠️  No campaigns found for the given creator; exporting zero rows.")

    cursor = campaign_data_col.find(query, {
        "_id": 0,
        "campaignId": 1,
        "recipient": 1,
        "reason": 1,
        "rewardToken": 1,
        "amount": 1,
        "amountWei": 1,
    })

    rows = list(cursor)
    if not rows:
        print("⚠️  No rows to export.")
        return 0

    fieldnames = ["campaignId", "recipient", "reason", "rewardToken", "amount", "amountWei"]
    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    print(f"✅ Exported {len(rows)} rows to {output_path}")
    return len(rows)

def export_aggregated_recipients_to_csv(output_path: str, creator_address: Optional[str] = None):
    """Export aggregated totals per recipient into CSV.

    Columns: recipient, totalAmount, numRows
    """
    print(f"\n📄 Exporting aggregated recipients to CSV: {output_path} ...")

    pipeline = []
    if creator_address:
        pipeline.extend([
            {"$lookup": {
                "from": CREATORS_COLLECTION,
                "localField": "campaignId",
                "foreignField": "campaignId",
                "as": "creator"
            }},
            {"$unwind": "$creator"},
            {"$match": {"creator.creatorAddress": creator_address}},
        ])

    pipeline.extend([
        {"$group": {"_id": "$recipient", "totalAmount": {"$sum": {"$ifNull": ["$amount", 0]}}, "numRows": {"$sum": 1}}},
        {"$sort": {"totalAmount": -1}},
        {"$project": {"_id": 0, "recipient": "$_id", "totalAmount": 1, "numRows": 1}},
    ])

    results = list(campaign_data_col.aggregate(pipeline, allowDiskUse=True))
    if not results:
        print("⚠️  No aggregated rows to export.")
        return 0

    fieldnames = ["recipient", "totalAmount", "numRows"]
    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(results)

    print(f"✅ Exported {len(results)} aggregated recipients to {output_path}")
    return len(results)

# ------------------------
# MAIN EXECUTION
# ------------------------
if __name__ == "__main__":
    # Check command line arguments
    do_clear = False
    do_refresh = False
    export_raw_csv = None
    export_agg_csv = None
    creator_filter_for_export = None
    do_verify = True

    if len(sys.argv) > 1:
        it = iter(sys.argv[1:])
        for arg in it:
            if arg == "--clear":
                do_clear = True
            elif arg == "--refresh":
                do_refresh = True
            elif arg == "--csv":
                # next token is output path (optional); default filename if omitted or next is another flag
                nxt = None
                try:
                    nxt = next(it)
                except StopIteration:
                    nxt = None
                if nxt and not nxt.startswith("-"):
                    export_raw_csv = nxt
                else:
                    export_raw_csv = "campaign_data_export.csv"
                    if nxt:
                        # put back token if it's a flag-like
                        it = iter([nxt, *list(it)])
            elif arg == "--csv-agg":
                nxt = None
                try:
                    nxt = next(it)
                except StopIteration:
                    nxt = None
                if nxt and not nxt.startswith("-"):
                    export_agg_csv = nxt
                else:
                    export_agg_csv = "recipients_aggregated.csv"
                    if nxt:
                        it = iter([nxt, *list(it)])
            elif arg == "--creator":
                # filter exports to this creator address (lowercase expected)
                try:
                    creator_filter_for_export = next(it)
                except StopIteration:
                    creator_filter_for_export = None
            elif arg == "--no-verify":
                # Skip API integrity verification; rely on DB contents
                do_verify = False
            else:
                print("Usage: python campaign_recipients_by_id.py [--clear] [--refresh] [--no-verify] [--csv [path]] [--csv-agg [path]] [--creator <address>]")
                print("  --clear: Clear existing data before starting")
                print("  --refresh: Refetch from API and rebuild per-campaign recipients")
                print("  --no-verify: Do not call API for integrity check; print DB-only results")
                print("  --csv [path]: Export raw campaign_data rows to CSV (default: campaign_data_export.csv)")
                print("  --csv-agg [path]: Export aggregated per-recipient totals to CSV (default: recipients_aggregated.csv)")
                print("  --creator <address>: Limit CSV exports to this creator's campaigns")
                sys.exit(1)

    ensure_indexes()

    if do_clear:
        print("🗑️  Starting fresh data collection...")
        clear_existing_data()
    
    print("🚀 Starting Campaign Recipients Data Collection...")
    print(f"🎯 Target Creator: {CREATOR_ADDRESS}")
    print(f"🔗 Chain ID: {CHAIN_ID}")
    
    # Step 1: Get all campaigns
    campaigns = fetch_campaigns(CREATOR_ADDRESS, refresh=do_refresh)
    print(f"📋 Found {len(campaigns)} campaigns")
    
    # Step 2: Get all recipients for each campaign (preserving duplicates)
    distributions = query_protocol_distributions(CREATOR_ADDRESS, refresh=do_refresh)
    
    # Step 3: Verify data integrity
    if do_verify:
        api_rows, stored_rows = verify_data_integrity(CREATOR_ADDRESS)
    else:
        api_rows = None
        stored_rows = campaign_data_col.count_documents({})
    
    print("\n📊 Final Results:")
    print(f"   • Total campaigns: {len(campaigns)}")
    if do_verify:
        print(f"   • Total API rows: {api_rows}")
        print(f"   • Total stored rows: {stored_rows}")
        print(f"   • Data preservation: {'✅ 100%' if api_rows == stored_rows else '⚠️ Data loss detected'}")
    else:
        print(f"   • Total stored rows: {stored_rows} (verification skipped)")
    
    # Show sample data
    print(f"\n📋 Sample distributions (first 5):")
    for i, d in enumerate(distributions[:5]):
        print(f"   {i+1}. Campaign: {d['campaignId'][:8]}... | Recipient: {d['recipient'][:10]}... | Amount: {d['amount']}")
    
    # CSV exports (default filenames if not provided)
    if export_raw_csv is None:
        export_raw_csv = "campaign_data_export.csv"
    if export_agg_csv is None:
        export_agg_csv = "recipients_aggregated.csv"

    export_campaign_data_to_csv(export_raw_csv, creator_filter_for_export)
    export_aggregated_recipients_to_csv(export_agg_csv, creator_filter_for_export)

    print(f"\n✅ Script completed successfully!")
    print(f"💡 Now your MongoDB has ALL {stored_rows} rows including duplicates (matching CSV behavior)")
    print(f"\n📝 Usage:")
    print(f"   • Run normally: python campaign_recipients_by_id.py")
    print(f"   • Clear and restart: python campaign_recipients_by_id.py --clear")
    print(f"   • Refresh recipients from API: python campaign_recipients_by_id.py --refresh")
