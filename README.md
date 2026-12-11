# FinDailyKG data

Download the dataset ZIPs from **GitHub Releases**. Select a dataset below, open the newest release, and expand **Assets**. Each release records the Kaggle version and its publication date.

| Dataset | GitHub downloads | Kaggle source |
| --- | --- | --- |
| GDELT financial news and organization mentions | [GDELT releases](https://github.com/wilmerhenao/findailykg/releases?q=gdelt) | [GDELT dataset](https://www.kaggle.com/datasets/verracodeguacas/findkg-gdelt-based-financial-news-and-mentions) |
| Wikidata entity enrichment | [Wikidata releases](https://github.com/wilmerhenao/findailykg/releases?q=wikidata) | [Wikidata dataset](https://www.kaggle.com/datasets/verracodeguacas/findkg-wikidata-entity-enrichment-kg) |
| SEC EDGAR filings index | [SEC releases](https://github.com/wilmerhenao/findailykg/releases?q=sec-v) | [SEC dataset](https://www.kaggle.com/datasets/verracodeguacas/sec-edgar-filings-index) |

### Opening a download

A single `.zip` opens directly. For a split archive, download all numbered parts from the same release into one directory. The release notes include the exact command to join them. Each release includes `SHA256SUMS` for the individual downloads and `manifest.json` with the SHA-256 of the original Kaggle ZIP.

### Updates

GitHub Actions checks Kaggle daily at 12:37 UTC. A new Kaggle version gets its own release. Earlier versions keep their download links. You can also trigger a check from **Actions → Mirror Kaggle datasets → Run workflow**.
