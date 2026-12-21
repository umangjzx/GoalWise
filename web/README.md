# goalwise web app

Next.js (App Router, TypeScript, Tailwind) front end for the goalwise planner. It has no business logic: it posts the
household and goals to the FastAPI service and plots what comes back.

```
npm install
npm run dev          # http://localhost:3000, proxies /api/* to http://127.0.0.1:8000
npm run build && npm start
```

Set `BACKEND_URL` to point at a different API host. Start the API first from the project root:

```
python -m uvicorn src.api.main:app --port 8000
```

Pages: `/` plan builder and results, `/backtest` Stage 4 results, `/about` method and limits.
