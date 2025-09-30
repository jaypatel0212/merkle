import gspread
from google.oauth2.service_account import Credentials
import pandas as pd
import json
import os

class GoogleSheetsReader:
    def __init__(self, credentials_path):
        """Initialize Google Sheets connection using service account credentials"""
        self.credentials_path = credentials_path
        self.gc = None
        self.sheet = None
        
    def connect(self):
        """Connect to Google Sheets using service account"""
        try:
            # Define the scope
            scope = [
                'https://www.googleapis.com/auth/spreadsheets',
                'https://www.googleapis.com/auth/drive'
            ]
            
            # Load credentials
            creds = Credentials.from_service_account_file(
                self.credentials_path, 
                scopes=scope
            )
            
            # Authorize and create client
            self.gc = gspread.authorize(creds)
            print("✅ Successfully connected to Google Sheets API")
            return True
            
        except Exception as e:
            print(f"❌ Error connecting to Google Sheets: {str(e)}")
            return False
    
    def open_sheet(self, sheet_id):
        """Open a specific Google Sheet by ID"""
        try:
            self.sheet = self.gc.open_by_key(sheet_id)
            print(f"✅ Successfully opened sheet: {self.sheet.title}")
            return True
        except Exception as e:
            print(f"❌ Error opening sheet: {str(e)}")
            return False
    
    def list_worksheets(self):
        """List all worksheets in the current sheet"""
        if not self.sheet:
            print("❌ No sheet is currently open")
            return []
        
        worksheets = self.sheet.worksheets()
        print(f"📋 Found {len(worksheets)} worksheets:")
        for i, ws in enumerate(worksheets, 1):
            print(f"  {i}. {ws.title}")
        return worksheets
    
    def read_worksheet(self, worksheet_name):
        """Read data from a specific worksheet"""
        if not self.sheet:
            print("❌ No sheet is currently open")
            return None
        
        try:
            worksheet = self.sheet.worksheet(worksheet_name)
            data = worksheet.get_all_records()
            print(f"✅ Successfully read {len(data)} rows from '{worksheet_name}'")
            return data
        except Exception as e:
            print(f"❌ Error reading worksheet '{worksheet_name}': {str(e)}")
            return None
    
    def read_all_worksheets(self):
        """Read data from all worksheets in the current sheet"""
        if not self.sheet:
            print("❌ No sheet is currently open")
            return {}
        
        worksheets = self.list_worksheets()
        all_data = {}
        
        for ws in worksheets:
            data = self.read_worksheet(ws.title)
            if data:
                all_data[ws.title] = data
        
        return all_data
    
    def get_worksheet_info(self, worksheet_name):
        """Get detailed information about a worksheet"""
        if not self.sheet:
            print("❌ No sheet is currently open")
            return None
        
        try:
            worksheet = self.sheet.worksheet(worksheet_name)
            info = {
                'title': worksheet.title,
                'row_count': worksheet.row_count,
                'col_count': worksheet.col_count,
                'url': worksheet.url
            }
            return info
        except Exception as e:
            print(f"❌ Error getting info for worksheet '{worksheet_name}': {str(e)}")
            return None

def main():
    # Path to your credentials file
    credentials_path = r"C:\Users\jaypa\Downloads\tool-473305-beb87ce2a9f4.json"
    
    # Initialize the reader
    reader = GoogleSheetsReader(credentials_path)
    
    # Connect to Google Sheets
    if not reader.connect():
        return
    
    # You need to provide the Google Sheet ID
    # The sheet ID is the long string in the URL between /d/ and /edit
    # Example: https://docs.google.com/spreadsheets/d/1ABC123...XYZ/edit
    # The ID would be: 1ABC123...XYZ
    
    print("\n" + "="*60)
    print("GOOGLE SHEETS READER SETUP")
    print("="*60)
    print("✅ Service account credentials loaded")
    print("✅ Google Sheets API connection established")
    print("\n📝 Next steps:")
    print("1. Please provide your Google Sheet ID")
    print("2. The sheet ID is found in the URL between /d/ and /edit")
    print("3. Once provided, I can read all your protocol data")
    print("\n🔍 Expected protocols:")
    protocols = ["Sushi", "Steer", "IndexCoop", "Contago", "Lido", 
                "Covernant", "Compound", "Beefy", "Bedrock", "Threshold"]
    for protocol in protocols:
        print(f"   - {protocol} Campaigns")
        print(f"   - {protocol} Claimed Data")
    print(f"\n📊 Total expected sheets: {len(protocols) * 2}")

if __name__ == "__main__":
    main()
