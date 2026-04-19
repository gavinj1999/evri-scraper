# Evri Scraper

Automated scraping system for Evri Courier manifests using Android ADB automation.

## ✅ Working Method: UIAutomator XML Parsing

**IMPORTANT**: Use `android_manifest_scraper.py` - it uses UIAutomator XML dumps, NOT OCR.

### Why UIAutomator > OCR

- **Exact text extraction** from UI elements (no parsing errors)
- **Precise coordinates** from XML element bounds  
- **Structured parsing** that understands manifest format
- **Reliable and fast** - no OCR confidence issues
- **Layout-independent** - survives app UI changes

### Key Files

- `android_manifest_scraper.py` - ✅ **PRIMARY SCRAPER** (UIAutomator XML-based)
- `auto_scrape_all.py` - Batch scraper with shared logic
- `ocr_scraper.py` - ❌ **AVOID** - OCR-based (unreliable)
- `trigger_server.py` - HTTP trigger service
- `.env` - Credentials (not in git)
- `rates.json` - Per-round parcel rates
- `evri.db` - SQLite database

### Working Example (2026-04-19)

Successfully scraped Round 596434, Date 18/04/2026:
- **101 parcels** parsed perfectly
- Clean structured data with addresses, barcodes, types
- No OCR errors or parsing issues

```bash
# Test single manifest
python3 android_manifest_scraper.py --date 2026-04-18 --rounds 596434

# Scrape yesterday  
python3 android_manifest_scraper.py --date yesterday
```

### Architecture

1. **ADB + UIAutomator** - Gets UI hierarchy as XML
2. **XML Parsing** - Finds elements by text, extracts coordinates  
3. **Manifest Navigation** - Selects round/date, opens detailed view
4. **Structured Parsing** - Extracts parcel data from text list
5. **Upload/DB Sync** - Saves to dashboard and local SQLite

### LaunchAgents (Scheduled)

- `space.mrpicklewick.evri-morning` - 6:30am daily
- `space.mrpicklewick.evri-evening` - 7:00pm daily  
- `space.mrpicklewick.evri-trigger` - HTTP trigger server
- `space.mrpicklewick.evri-capture` - Passive monitor

## Navigation Flow

```
Home → More tab → Manifests → Manage manifests
├── Select Round (dropdown)
├── Select Date (manifest picker) 
└── Detailed view → Parse manifest items
```

## Device Setup

- **Device**: Huawei (JRQ4C19927001162)
- **Connection**: USB to Mac mini
- **Requirements**: ADB enabled, UIAutomator working
- **Note**: WebView/DevTools not available on this device

## ⚠️ Critical Notes

- **Never use OCR** for manifest parsing (unreliable)
- **UIAutomator XML** is the proven working method
- App layout changes broke coordinate-based approaches
- UIAutomator XML survives app updates