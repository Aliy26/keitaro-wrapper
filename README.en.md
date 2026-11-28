# Keitaro wrapper

A small web app on top of the Keitaro Admin API (the training emulator):

1. **Campaign creator.** Takes a campaign name, a country code and an offer
   and creates a campaign with two streams: everyone from that country goes to
   Google, everyone else goes to the chosen offer. Domain, group and traffic
   source are set from the config.
2. **Campaign editor.** Adds, removes, brings back and pins offers in a
   campaign's offers stream, recalculates the shares, and publishes the result
   to Keitaro with a *Push to KT* button. Changes stay local drafts (the stream
   turns yellow) until they are pushed, and *Cancel* throws a draft away.

Stack: FastAPI, SQLAlchemy 2, Alembic (SQLite by default), httpx. The page is
plain HTML and JavaScript with no build step.

## Requirements

- Python 3.9 or newer
- An API key for the Keitaro emulator (sign in with GitHub, then use the
  "API ключ" button)

## Setup

```bash
git clone https://github.com/Aliy26/keitaro-wrapper.git
cd keitaro-wrapper

python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
```

Edit `.env`:

| Variable | Meaning |
|---|---|
| `KEITARO_BASE_URL` | Admin API address, e.g. `https://keitaro-for-tests.etolegko.com/admin_api/v1` |
| `KEITARO_API_KEY` | Your API key (never commit it, `.env` is in `.gitignore`) |
| `KEITARO_DOMAIN_ID` | Domain given to new campaigns (emulator: `1813`) |
| `KEITARO_GROUP_ID` | Campaign group (emulator: `10332`, FORTESTS) |
| `KEITARO_SOURCE_ID` | Traffic source (emulator: `836`, FORTESTS) |
| `CAMPAIGN_PREFIX` | Added to every campaign name, e.g. `test_imamaliev_` |
| `DATABASE_URL` | Optional. Defaults to `sqlite:///./keitaro_wrapper.db` |

## Database migrations

```bash
alembic upgrade head
```

This creates the SQLite file and its three tables (`campaigns`, `streams`,
`stream_offers`). After changing a model, generate a new migration with
`alembic revision --autogenerate -m "add notes to campaigns"` and apply it with
the command above.

## Run

```bash
uvicorn app.main:app --reload
```

Open <http://127.0.0.1:8000>.

- **Create a campaign:** fill in a name, a country code (several codes can be
  separated by commas, e.g. `UZ, AU`) and search an offer by id or name.
- **Open an existing campaign:** pick it from the list of your Keitaro
  campaigns and click *Fetch streams from KT*.
- **Edit:** use Add, Remove, Bring back, Pin/Unpin on the offers stream, then
  *Push to KT* (or *Cancel*).
- **Language:** the page opens in English. The EN/RU switch in the top right
  changes the whole interface, error messages included. In Russian it uses the
  Keitaro terms (the *Push to KT* button is called "Опубликовать в KT").
- **Confirmation and Undo:** *Push to KT* asks for confirmation and lists what
  will change. *Remove* is only a draft change, so it has no confirmation; a
  toast with an *Undo* button appears instead.

## Tests

```bash
python -m pytest
```

The tests never call the real Keitaro. The client tests use a fake HTTP
transport, and the API tests run the whole app against an in-memory fake of
Keitaro and an in-memory database.

## How the editor behaves

- **Shares are whole numbers that always add up to 100.** The emulator
  truncates decimals and does not check the sum, so the wrapper guarantees it.
  When shares do not divide evenly, the first offers get the extra points
  (three offers: 34 / 33 / 33).
- **Drafts.** Every offer keeps its current state next to a snapshot of what
  Keitaro has. A stream with any difference is "unpublished" (yellow).
- **Remove** greys an offer out at 0%. After a push it disappears from Keitaro
  but stays in the list so it can be brought back. An offer that was added and
  never pushed is simply dropped.
- **Pin** freezes an offer's current share. Later changes only recalculate
  the other offers. If the pins make 100% impossible, the change is refused and
  nothing is modified. Pins exist only in this app, Keitaro does not know them.
- **Cancel** goes back to what Keitaro has. Pins are kept.
- **Push** replaces the stream's whole offer list in Keitaro. It is refused if
  the stream has no active offers or the shares do not add up to 100.
- **Fetch** brings in Keitaro's current state. Offers that were deleted in
  Keitaro turn grey, as if removed by hand. Unpublished drafts are kept.
- Streams without offers (like the country stream) are listed but not
  editable.

## Project layout

```
app/
  main.py        FastAPI endpoints and error handling
  creator.py     campaign creator (validation, creation, rollback)
  editor.py      add / remove / bring back / pin / cancel / push / merge
  shares.py      share calculation (pure function)
  keitaro.py     the only code that talks to the Keitaro API
  models.py      SQLAlchemy models (campaign, stream, offer link)
  sync.py        fetch a campaign and merge it into the database
  offers.py      cached offer catalog and search
  views.py       model -> JSON
  static/        the page (index.html)
alembic/         migrations
tests/           unit and end-to-end tests
```

## Known limits and what I would improve

- **No live statistics.** The original tool shows stats and trends next to
  each offer. The emulator has no click data, so those columns are left out.
- **Push overwrites.** It replaces the stream's offer list. If someone changes
  the same stream in Keitaro between a fetch and a push, their change is lost.
  A version check before pushing would fix that.
- **No authentication.** The app is meant to run locally with one API key.
- **Only the offers stream is editable.** Editing filters, redirect targets or
  stream order is not supported, and campaigns cannot be deleted from the app.
- **Campaign names are not checked for duplicates.**
- **"View in KT"** opens the emulator's campaign page. After a browser reload
  the emulator sometimes shows its campaign list instead; click the campaign
  name to open it.
