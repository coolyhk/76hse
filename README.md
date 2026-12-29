# HK Property Pulse (香港樓市每日走勢追蹤系統)

Self-hosted personal web application to track daily Hong Kong residential buying-market transactions, active asking listings, price-cut ratios, and weekly Centa-City Leading Index (CCL) benchmarks across 5 target districts (29 benchmark estates).

## Target Districts & Strict Estate Mapping
1. **四小龍 (`west_kowloon`):** 昇悅居, 宇晴軒, 泓景臺, 碧海藍天 (`Private`)
2. **將軍澳 (`tko`):**
   - 市中心: 天晉, 將軍澳廣場, 君傲灣, 將軍澳中心 (`Private`)
   - 坑口: 蔚藍灣畔, 東港城, 新寶城 (`Private`)
   - 調景嶺: 都會駅, 維景灣畔 (`Private`)
   - 日出康城: LOHAS Park (`Private`)
3. **青衣 (`tsing_yi`):** 盈翠半島, 灝景灣, 翠怡花園, 青怡花園, 美景花園 (`Private`), **宏福花園** (`HOS / 夾屋`)
4. **土瓜灣 (`to_kwa_wan`):** 翔龍灣, 傲雲峰, 農圃道18號, 欣榮花園, 啟岸, 津匯 (`Private`)
5. **紅磡 (`hung_hom`):** 黃埔花園, 海逸豪園, 海濱南岸, 半島豪庭, 都會軒 (`Private`)

## Quick Start (Docker Compose)

```bash
cp .env.example .env
docker compose up --build -d
```

- **Dashboard UI:** http://localhost:3000
- **FastAPI Docs:** http://localhost:8000/docs
- **Persistent SQLite WAL Database:** `./data/hk_property.db`

## Local Development & CLI Scripts

### 1. Seed 90+ Days Historical Data & Live Scrape
```bash
cd backend
python scripts/seed_demo.py --seed-demo --days 120 --with-live
```

### 2. Verify Live Scrapers
```bash
cd backend
python scripts/verify_scrapers.py --sources centanet,28hse,midland --quick
```

### 3. Run Backend & Frontend Locally
```bash
# Terminal 1 (Backend - Port 8000, Daily Scheduler at 08:30 HKT)
cd backend
uvicorn app.main:app --host 0.0.0.0 --port 8000

# Terminal 2 (Frontend - Port 3000)
cd frontend
npm install
npm run dev
```
