import os
import io
import json
import pytz
import yfinance as yf
import pandas as pd
from datetime import datetime, timedelta

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload


# =========================
# STOCK UNIVERSE
# =========================
symbol_map = {

    # Financial / NBFC / Exchanges
    "MCX.NS": ("Financial Services", "Multi Commodity Exchange"),
    "IEX.NS": ("Financial Services", "Indian Energy Exchange"),
    "BSE.NS": ("Financial Services", "BSE Limited"),
    "CDSL.NS": ("Financial Services", "Central Depository Services"),
    "MUTHOOTFIN.NS": ("Financial Services", "Muthoot Finance"),
    "MANAPPURAM.NS": ("Financial Services", "Manappuram Finance"),
    "CANBK.NS": ("Financial Services", "Canara Bank"),
    "UNIONBANK.NS": ("Financial Services", "Union Bank of India"),
    "FEDERALBNK.NS": ("Financial Services", "Federal Bank"),

    # Chemicals (Very Active Segment)
    "UPL.NS": ("Chemicals", "UPL"),
    "SRF.NS": ("Chemicals", "SRF Limited"),
    "DEEPAKNTR.NS": ("Chemicals", "Deepak Nitrite"),
    "PIIND.NS": ("Chemicals", "PI Industries"),
    "AARTIIND.NS": ("Chemicals", "Aarti Industries"),
    "NAVINFLUOR.NS": ("Chemicals", "Navin Fluorine"),

    # Defence (High Momentum Stocks)
    "HAL.NS": ("Defence", "Hindustan Aeronautics"),
    "BHEL.NS": ("Capital Goods", "BHEL"),
    "COCHINSHIP.NS": ("Defence", "Cochin Shipyard"),
    "MAZDOCK.NS": ("Defence", "Mazagon Dock"),
    "BDL.NS": ("Defence", "Bharat Dynamics"),

    # Realty (Good Intraday Movers)
    "LODHA.NS": ("Real Estate", "Macrotech Developers"),
    "OBEROIRLTY.NS": ("Real Estate", "Oberoi Realty"),
    "PRESTIGE.NS": ("Real Estate", "Prestige Estates"),
    "GODREJPROP.NS": ("Real Estate", "Godrej Properties"),
    "PHOENIXLTD.NS": ("Real Estate", "Phoenix Mills"),

    # Retail / Consumption
    "DMART.NS": ("Retail", "Avenue Supermarts"),
    "TRENT.NS": ("Retail", "Trent"),
    "NYKAA.NS": ("Retail", "FSN E-Commerce Ventures"),
    "ZOMATO.NS": ("Consumer Services", "Zomato"),
    "PAYTM.NS": ("Fintech", "One97 Communications"),

    # Infrastructure / EPC
    "RVNL.NS": ("Infrastructure", "Rail Vikas Nigam"),
    "IRFC.NS": ("Infrastructure", "Indian Railway Finance Corporation"),
    "KEC.NS": ("Infrastructure", "KEC International"),
    "KNRCON.NS": ("Infrastructure", "KNR Constructions"),

    # Airlines / Transport
    "INDIGO.NS": ("Transport", "InterGlobe Aviation"),
    "CONCOR.NS": ("Transport", "Container Corporation of India"),

    # Agri / Fertilizer
    "COROMANDEL.NS": ("Agri Inputs", "Coromandel International"),
    "GNFC.NS": ("Chemicals", "Gujarat Narmada Valley Fertilizers"),
    "CHAMBLFERT.NS": ("Fertilizers", "Chambal Fertilizers"),

    # Healthcare / Diagnostics
    "LALPATHLAB.NS": ("Healthcare", "Dr Lal PathLabs"),
    "METROPOLIS.NS": ("Healthcare", "Metropolis Healthcare"),
    "FORTIS.NS": ("Healthcare", "Fortis Healthcare"),

    # Cement (Different from your previous)
    "JKCEMENT.NS": ("Construction", "JK Cement"),
    "RAMCOCEM.NS": ("Construction", "Ramco Cements"),

    # Power / Utilities
    "NHPC.NS": ("Utilities", "NHPC"),
    "TORNTPOWER.NS": ("Utilities", "Torrent Power"),
    "CESC.NS": ("Utilities", "CESC"),

}

# =========================
# GOOGLE DRIVE HELPERS
# =========================
def safe_drive_name(name: str) -> str:
    """Replace characters that break Drive query syntax"""
    return name.replace("'", "’")


def get_drive_service():
    token_json = os.environ.get("GDRIVE_OAUTH_TOKEN")
    client_secret_json = os.environ.get("GDRIVE_CLIENT_SECRET")

    if not token_json or not client_secret_json:
        raise RuntimeError("Missing OAuth secrets")

    token_info = json.loads(token_json)
    client_info = json.loads(client_secret_json)

    creds = Credentials(
        token=token_info.get("token"),
        refresh_token=token_info.get("refresh_token"),
        token_uri=client_info["installed"]["token_uri"],
        client_id=client_info["installed"]["client_id"],
        client_secret=client_info["installed"]["client_secret"],
        scopes=["https://www.googleapis.com/auth/drive"],
    )

    return build("drive", "v3", credentials=creds)


def get_or_create_folder(service, name, parent_id):
    safe_name = safe_drive_name(name)

    query = (
        f"name='{safe_name}' and "
        f"mimeType='application/vnd.google-apps.folder' and "
        f"'{parent_id}' in parents and trashed=false"
    )

    result = service.files().list(q=query, fields="files(id)").execute()
    files = result.get("files", [])

    if files:
        return files[0]["id"]

    folder = service.files().create(
        body={
            "name": safe_name,
            "mimeType": "application/vnd.google-apps.folder",
            "parents": [parent_id],
        },
        fields="id",
    ).execute()

    return folder["id"]


# =========================
# MAIN PIPELINE
# =========================
def main():
    ist = pytz.timezone("Asia/Kolkata")
    now_ist = datetime.now(ist)

    print("=" * 60)
    print("JOB STARTED AT (IST):", now_ist)
    print("=" * 60)

    target_date_str = now_ist.strftime("%Y-%m-%d")
    drive_service = get_drive_service()

    ROOT_FOLDER_NAME = "Market_47"

    # Ensure root folder exists
    root_query = (
        f"name='{ROOT_FOLDER_NAME}' and "
        f"mimeType='application/vnd.google-apps.folder' and trashed=false"
    )

    root_result = drive_service.files().list(
        q=root_query, fields="files(id)"
    ).execute()

    if root_result["files"]:
        root_folder_id = root_result["files"][0]["id"]
    else:
        root_folder_id = drive_service.files().create(
            body={
                "name": ROOT_FOLDER_NAME,
                "mimeType": "application/vnd.google-apps.folder",
            },
            fields="id",
        ).execute()["id"]

    for symbol, (sector, company) in symbol_map.items():
        try:
            print(f"\n📥 {company} ({symbol}) | {sector} | {target_date_str}")

            df = yf.download(
                symbol,
                interval="1m",
                start=target_date_str,
                end=(now_ist + timedelta(days=1)).strftime("%Y-%m-%d"),
                progress=False,
            )

            if df.empty:
                print("⚠️ No data available")
                continue

            if df.index.tzinfo is None:
                df.index = df.index.tz_localize("UTC").tz_convert(ist)
            else:
                df.index = df.index.tz_convert(ist)

            df.reset_index(inplace=True)

            sector_id = get_or_create_folder(drive_service, sector, root_folder_id)
            company_id = get_or_create_folder(drive_service, company, sector_id)

            filename = f"{symbol.replace('^','').replace('.','_')}_{now_ist.strftime('%Y_%m_%d')}.parquet"

            buffer = io.BytesIO()
            df.to_parquet(buffer, index=False)
            buffer.seek(0)

            media = MediaIoBaseUpload(
                buffer, mimetype="application/octet-stream", resumable=False
            )

            drive_service.files().create(
                body={"name": filename, "parents": [company_id]},
                media_body=media,
                fields="id",
            ).execute()

            print(f"✅ Uploaded → {sector}/{company}/{filename}")

        except Exception as e:
            print(f"❌ Failed for {symbol}: {e}")


if __name__ == "__main__":
    main()
