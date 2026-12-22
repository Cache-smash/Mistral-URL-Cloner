# WNCPARTSLNGERS Listing Cloner

Local-first FastAPI app that turns a batch of auto-parts URLs into editable listing drafts and an eBay Motors Seller Hub CSV. eBay listings use the Trading API `GetItem`; Amazon, RockAuto, NAPA, and other catalog pages use a lazy Camoufox browser fallback. Competitor seller metadata, storefront HTML, policies, tracking assets, and non-product images are excluded from the standardized product model.

## Stack

- Python 3.12+, FastAPI, uv, httpx, BeautifulSoup/lxml
- Camoufox only when a non-eBay URL or an HTTP anti-bot fallback requires it
- Pillow + pillow-avif-plugin for in-memory normalization to 1600x1600 JPEG
- DuckDB for optional local ePID/MVL lookups, SQLite for history and Cloudinary retries
- Gemini structured outputs for generic catalog fallback when `GEMINI_API_KEY` is present

## Setup on Windows 11

1. Install [Doppler CLI](https://docs.doppler.com/docs/cli-install) and [uv](https://docs.astral.sh/uv/).
2. From this project folder:

   ```powershell
   doppler setup
   uv sync
   ```

3. Add the required secrets in Doppler; do not create `.env` files:

   - `EBAY_APP_ID`
   - `EBAY_CERT_ID`
   - `EBAY_REFRESH_TOKEN`
   - `GEMINI_API_KEY`
   - `CLOUDINARY_CLOUD_NAME`
   - `CLOUDINARY_API_KEY`
   - `CLOUDINARY_API_SECRET`
   - Optional: `DUCKDB_PATH`

4. Start the app:

   ```powershell
   ./Start-App.ps1
   ```

   Or run the equivalent command directly:

   ```powershell
   doppler run --only-secrets -- uv run uvicorn app:app --host 127.0.0.1 --port 8000
   ```

Open `http://127.0.0.1:8000`.

## Workflow

1. Paste one or more eBay, Amazon, RockAuto, NAPA, or other catalog URLs.
2. Set condition, price markup, and optional weight override.
3. Click **Clone & Process**.
4. Review SKU, SEO title, item specifics, fitment, description HTML, and photo status.
5. Download **Seller Hub CSV** or use **Publish Live via Trading API**.

> Do not open exported CSV files in Excel before upload. Excel can strip leading zeros from MPNs, UPCs, ZIP codes, and category IDs.

## CSV format

The export writes the eBay Motors site-context row first, followed by the dynamic column header and listing rows. Parent rows use `Action=Add`; fitment rows follow immediately with blank `Action`/`CustomLabel`, `Relationship=Compatibility`, and pipe-delimited `RelationshipDetails`.

## Tests

```powershell
uv run pytest -q
```

## Notes

- Secrets are read from environment variables supplied by Doppler. The app validates presence with boolean checks and never logs secret values.
- The Camoufox browser is not started for eBay API clones or application startup.
- Cloudinary failures are queued in `clone_history.sqlite3` without blocking CSV generation.
- Use only with content and images you have the right to list, and follow each source site's terms.
