# StockAnalyzer

Reports on US-listed companies from their own filings with the SEC, in an 8-bit
office where a character does each real step of the work. Ask for a company at
the front desk, watch the records clerk, the analysts and the writer do their
part, and read the report.

A report has a business rating, an estimated value from a discounted cash flow,
the past years' figures, margins, what changed since the year before, and facts
worth checking. **It never holds a share price or a buy, hold or sell call**,
because reports are shared between users. A call needs a price, which each user
enters privately on the Ratings page. Nothing here is financial advice, and the
ratings have not been tested against later returns.

The older interface is still there, called **classic**, one click away in the
menu. Both share the same addresses, data and rules.

## Running it

You need Docker with Compose.

```bash
cp .env.example .env    # then fill it in: see the comments in the file
make up                 # backend on :8000, frontend on :3000, PostgreSQL on :5433
```

Open http://localhost:3000. The API's own documentation is at
http://localhost:8000/docs, and `GET /healthz` says whether the database, its
schema and a worker are fine.

Analyses need `SEC_CONTACT_EMAIL`: the SEC asks automated clients for a contact
address. Without it nothing is sent and an analysis fails, saying why.

`make help` lists every command. The usual ones:

```bash
make test-local                              # backend tests (cd backend && uv sync --frozen first)
make lint                                    # ruff and mypy, as CI runs them
cd frontend && npm run lint && npm test      # frontend checks
cd frontend && npm run build && npm run test:e2e   # browser tests, on the production build
```

## Where to read more

- **`CLAUDE.md`**: how the code works and the rules it follows: the analysis
  queue, the SEC data and its pitfalls, accounts and payments, the office, and
  what each test protects.
- **`docs/deployment.md`**: the production stack, deploying and rolling back,
  backups and restoring them, and setting up a server.
- **GitHub issue #54**: the roadmap.

## Stack

FastAPI, SQLAlchemy 2 and Pydantic v2 on Python 3.11; Next.js 15 with
TypeScript and Tailwind; PostgreSQL. Company figures come from SEC EDGAR. The
classic interface's market pages still use Financial Modeling Prep. Payments
are through Stripe. A push to `main` that passes CI builds both images and
deploys them.

## Licence

All rights reserved (`LICENSE`). The code is public to read, but not licensed for
reuse. That can be opened later; a licence given cannot be taken back (#51).
