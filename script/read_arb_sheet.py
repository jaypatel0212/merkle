import gspread
from google.oauth2.service_account import Credentials
import pandas as pd
import json
import os
from datetime import datetime

class ARBSheetReader:
    def __init__(self, credentials_path, sheet_id):
        """Initialize Google Sheets connection for ARB token distribution data"""
        self.credentials_path = credentials_path
        self.sheet_id = sheet_id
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
    
    def open_sheet(self):
        """Open the ARB token distribution Google Sheet"""
        try:
            self.sheet = self.gc.open_by_key(self.sheet_id)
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
    
    def analyze_protocol_data(self, all_data):
        """Analyze the structure of protocol data"""
        protocols = ["Sushi", "Steer", "IndexCoop", "Contago", "Lido", 
                    "Covernant", "Compound", "Beefy", "Bedrock", "Threshold"]
        
        analysis = {
            'total_sheets': len(all_data),
            'protocols_found': [],
            'missing_sheets': [],
            'sheet_structure': {}
        }
        
        for protocol in protocols:
            campaign_sheet = f"{protocol} Campaigns"
            claimed_sheet = f"{protocol} Claimed Data"
            
            protocol_info = {
                'campaigns': campaign_sheet in all_data,
                'claimed_data': claimed_sheet in all_data,
                'campaign_rows': len(all_data.get(campaign_sheet, [])),
                'claimed_rows': len(all_data.get(claimed_sheet, []))
            }
            
            if protocol_info['campaigns'] or protocol_info['claimed_data']:
                analysis['protocols_found'].append(protocol)
            else:
                analysis['missing_sheets'].append(protocol)
            
            analysis['sheet_structure'][protocol] = protocol_info
        
        return analysis
    
    def save_data_to_files(self, all_data, output_dir="data"):
        """Save all sheet data to individual CSV files"""
        if not os.path.exists(output_dir):
            os.makedirs(output_dir)
        
        saved_files = []
        for sheet_name, data in all_data.items():
            if data:  # Only save if there's data
                # Clean sheet name for filename
                clean_name = sheet_name.replace(" ", "_").replace("/", "_")
                filename = f"{output_dir}/{clean_name}.csv"
                
                df = pd.DataFrame(data)
                df.to_csv(filename, index=False)
                saved_files.append(filename)
                print(f"💾 Saved {len(data)} rows to {filename}")
        
        return saved_files

def main():
    # Configuration
    credentials_path = r"C:\Users\jaypa\Downloads\tool-473305-beb87ce2a9f4.json"
    sheet_id = "1tLwkUKwb3WHzK9Ibo3NTb_1iwR1Icz_UM2pyGUhtUX4"
    
    print("🚀 ARB Token Distribution Sheet Reader")
    print("=" * 50)
    
    # Initialize the reader
    reader = ARBSheetReader(credentials_path, sheet_id)
    
    # Connect to Google Sheets
    if not reader.connect():
        return
    
    # Open the specific sheet
    if not reader.open_sheet():
        return
    
    # List all worksheets
    worksheets = reader.list_worksheets()
    
    # Read all data
    print("\n📖 Reading all worksheet data...")
    all_data = reader.read_all_worksheets()
    
    # Analyze the data structure
    print("\n🔍 Analyzing protocol data structure...")
    analysis = reader.analyze_protocol_data(all_data)
    
    # Print analysis results
    print("\n📊 ANALYSIS RESULTS")
    print("=" * 30)
    print(f"Total sheets found: {analysis['total_sheets']}")
    print(f"Protocols with data: {len(analysis['protocols_found'])}")
    print(f"Missing protocols: {len(analysis['missing_sheets'])}")
    
    print("\n📋 Protocol Details:")
    for protocol, info in analysis['sheet_structure'].items():
        status = "✅" if info['campaigns'] and info['claimed_data'] else "⚠️" if info['campaigns'] or info['claimed_data'] else "❌"
        print(f"  {status} {protocol}:")
        print(f"    - Campaigns: {info['campaign_rows']} rows" if info['campaigns'] else "    - Campaigns: Not found")
        print(f"    - Claimed Data: {info['claimed_rows']} rows" if info['claimed_data'] else "    - Claimed Data: Not found")
    
    if analysis['missing_sheets']:
        print(f"\n❌ Missing protocols: {', '.join(analysis['missing_sheets'])}")
    
    # Save data to files
    print("\n💾 Saving data to CSV files...")
    saved_files = reader.save_data_to_files(all_data)
    print(f"✅ Saved {len(saved_files)} files to 'data/' directory")
    
    # Show sample data structure
    print("\n🔍 Sample Data Structure:")
    for sheet_name, data in list(all_data.items())[:2]:  # Show first 2 sheets
        if data:
            print(f"\n📄 {sheet_name} (first 3 rows):")
            df = pd.DataFrame(data)
            print(df.head(3).to_string())
            print(f"Columns: {list(df.columns)}")
    
    print("\n✅ Analysis complete! Ready for data modification.")
    return all_data, analysis

if __name__ == "__main__":
    main()
