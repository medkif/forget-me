# Forget Me

Find out which companies have your personal data, using your Gmail export.

Forget Me reads the sender headers in a Google Takeout `.mbox` file and lists each
company that has written to you. You can then mark each one for a GDPR deletion or
access request, record the date you sent it, and see when the one-month deadline falls.

- **Everything runs on your computer.** There are no accounts, no internet calls, and no
  telemetry. The app refuses any network connection that leaves your computer. With Docker,
  it also runs on an internal network with no route out.
- **Headers only.** Message bodies and attachments are never read.
- **Your mail is never copied.** The export is streamed from your browser through the
  app and is not written to disk.
- **Gmail only, for now.**

![The Forget Me company list, with sample data](images/screenshot.png)

*The company list, shown with sample data.*

See [PRIVACY.md](PRIVACY.md) for exactly what is read and what is stored.

## Get the app

**Most people:** download the app for Mac (Apple silicon) or Windows from the
[releases page](https://github.com/medkif/forget-me/releases) and open it. Nothing else to
install. The app is not signed by Apple or Microsoft, so the first time you open it your computer
warns you. [INSTALL.md](INSTALL.md) shows how to open it anyway and how to check the download.

The app opens in your browser and has no window of its own. To stop it, click **Quit Forget Me**
on the page, or close the tab and it stops by itself after 30 minutes.

**Intel Mac, Linux, or want the stricter setup?** Use Docker (below). The step-by-step guide for
people new to Docker and Git is also in [INSTALL.md](INSTALL.md).

## Prerequisites

- **A Gmail Takeout export** of your All mail label (see the next section).
- **A web browser** on the same computer. The app is opened at `127.0.0.1`, so it is not reachable from other machines.
- **The app:** a Mac with Apple silicon and macOS 11 or later, or 64-bit Windows 10 or 11.
- **To run with Docker:**
  - Docker Desktop (macOS or Windows) or Docker Engine with the Compose plugin (Linux). Docker Desktop must be running before you start.
  - On Windows, Docker Desktop with the WSL 2 backend.
  - Git, to clone the repository.
- **To run without Docker (developers):** Python 3.9 or newer and Git. No pip packages are needed.

## Before you start: get your export

1. Go to <https://takeout.google.com> and deselect everything except **Mail**.
2. Under Mail, choose the **All mail** label and the **MBOX** format.
3. Download the archive and unzip it. You need the file called
   `All mail Including Spam and Trash.mbox` (the name may vary slightly).

Keep the file wherever it is. You will choose it in the browser. Do **not** move it into
this project folder.

## Run it with Docker (stricter)

Check the [prerequisites](#prerequisites) first. Docker must be **running** before you start.

**macOS and Linux**

```sh
git clone https://github.com/medkif/forget-me.git
cd forget-me
docker compose up --build
```

**Windows** (PowerShell, with Docker Desktop running and WSL 2 enabled)

```powershell
git clone https://github.com/medkif/forget-me.git
cd forget-me
docker compose up --build
```

When the containers are up, the app prints a link like this in the terminal:

```
  http://127.0.0.1:8765/?t=<token>
```

The `<token>` part is a long string of letters, digits, `-` and `_`. Copy the whole line from the terminal.

Open that link in your browser. The token after `?t=` is needed for every request, so keep
the link private. If the page says the link is missing its token, the copy was cut short or
changed; copy the line again.

The app walks you through seven steps, listed on the left of the page. You can go back to an
earlier step at any time; steps 4 to 7 open once your file has been read.

1. **About you**: your name and email address, used to sign and address the request letters.
2. **Get your Gmail export**: how to download your mail from Google Takeout.
3. **Choose your file**: choose your `.mbox` file (or drop it on the page) and wait for the
   count to finish.
4. **Review companies**: decide Delete, Access request, Keep or Ignore for each company. Click
   a company to see its details, enter a request date, or copy a GDPR deletion (Article 17) or
   access (Article 15) letter to send from your own mail program.
5. **Find privacy addresses**: type the privacy address for each company you decided Delete,
   or let an AI look for them (see below).
6. **Send requests**: open each letter in Gmail, send it there, then press **Mark as sent** to
   start the one-month deadline.
7. **Track replies**: the request dates, the deadlines and whether your Sent mail has each request.

Stop the app with `Ctrl+C`, or run `docker compose down` from another terminal.

Your triage decisions are kept in a Docker volume called `forget-me-data`. They survive
restarts and re-running the analysis. To delete them, run `docker compose down -v`.

## Run it without Docker (developers)

You need Python 3.9 or newer (see [prerequisites](#prerequisites)). No packages are installed.

```sh
cd backend && python3 -m forgetme   # macOS / Linux
cd backend && py -m forgetme         # Windows
```

Options: `--port 9000`, `--data-dir ./data`, `--keep-subjects` (see below). This runs the app
directly on the loopback address, without the containers. The network guard still refuses any
connection that leaves the computer.

To run it the way the downloadable app does (free port, browser opens by itself, data in this
account's app data folder, Quit button):

```sh
cd backend && python3 -m forgetme.desktop
```

## Making a release

The downloadable apps are built by GitHub Actions (`.github/workflows/release.yml`) with
PyInstaller, which is installed on GitHub's build machines only. Each build is smoke-tested
(`packaging/smoke_test.py`) before it is uploaded.

1. Set the new version in `backend/forgetme/__init__.py` and merge it to `main`.
2. Tag that commit `vX.Y.Z` (the same version) and push the tag.
3. The workflow makes a **draft** pre-release with the Mac and Windows downloads, `SHA256SUMS.txt`
   and a build-provenance attestation. Try the downloads, then publish the draft by hand.

A pull request that changes `packaging/` or the desktop code also runs the build, and the
builds can be downloaded from the run's page for testing.

## Tests

```sh
cd backend && python3 -m unittest discover -s tests
```

All fixtures are synthetic: fake names and `example.test` or `example.com` domains. No real
mail is used.

## Checking the isolation yourself

With the containers running:

```sh
# Only the proxy is published, and only on the loopback address:
docker compose port proxy 8080            # expect 127.0.0.1:8765

# The app has no route to the internet. This command must FAIL:
docker compose exec app python3 -c "import urllib.request as u; u.urlopen('https://example.com', timeout=5)"

# The app has no host mounts; only the triage volume is attached:
docker inspect forget-me-app-1 --format '{{json .Mounts}}'
```

The proxy container is the only one with an outward-facing network. That is required so
Docker can publish the port. It runs a small forwarder with no file-writing code, and it
holds no data.

## Options

| Option | What it does |
|---|---|
| `--keep-subjects` | Keep up to three example subject lines per company, in memory and in exports. Off by default. |
| `--include-personal` | Also list individual-person webmail (gmail.com, gmx.de…). Off by default. |
| `--me you@example.com` | Skip mail you sent, in addition to the Sent label. |

The same rules are used by the command-line tool, `find_companies.py`, which writes a CSV
without touching the browser UI:

```sh
cd backend && python3 find_companies.py "All mail Including Spam and Trash.mbox" --out companies.csv
```

## How it works

- **Companies** are grouped by base domain (`mail.news.shop.co.uk` → `shop.co.uk`).
- **Email services** (SendGrid, Amazon SES, Mailchimp and so on) hide the real sender. Forget Me
  looks for the company in Reply-To, List-Unsubscribe and Sender headers. If it cannot find
  it, the row is marked "via email service" and kept separate from other senders.
- **Likely account** means a subject line contains a word like "welcome", "verify",
  "Bestätigung" or "Bienvenue". It is a hint, not proof.
- **Dormant** means the last email is more than two calendar years old.
- **Deadline** is one calendar month after the date you sent a request (clamped to the
  month's last day).
- **CSV export** is UTF-8 with a byte-order mark, so Excel shows umlauts correctly. Choose
  comma or semicolon separators. Cells that start with `=`, `+`, `-` or `@` are prefixed with
  an apostrophe, so spreadsheets cannot run them as formulas.
- **Find privacy emails** is in step 5, under "Can't find an address?". It downloads a CSV of only the companies
  you decided **Delete**, with the domain, the sender name, your decision and the email count,
  plus three blank columns: `privacy_email`, `source_url` and `confidence`. The step also shows a
  prompt to copy into an AI that can search the web. The AI fills in the blank columns. The file
  does not include sender addresses, your address, subjects or notes. Check each address it
  returns against the company's own site before you send a request.

## Limits

- Results are kept in memory. After a restart, upload the export again; your decisions stay.
- Use the **All mail** export. Other Takeout labels overlap with it, so the same message can
  be counted twice.
- Gmail only. Outlook and Thunderbird are not supported yet.
- The "likely account" and email-service detection are heuristics and will sometimes be wrong.
  Check a company before you send a request.
- The app does not send requests for you. It only helps you keep track.

## Project layout

```
backend/                 Python: standard library only
  forgetme/
    analysis.py   header parsing and company grouping
    domains.py    webmail, multi-part suffix and email-service rules
    esp.py        finding the real sender behind an email service
    triage.py     decisions, deadlines, atomic storage
    view.py       merges decisions into the table and summary
    export.py     CSV for Excel and LibreOffice
    server.py     local JSON API and static files (security checks here)
    netguard.py   refuses any network connection that leaves this computer
    desktop.py    the downloadable app's entry point (data folder, browser, Quit, one copy)
    proxy.py      streaming forwarder for the proxy container
  tests/          unit and HTTP tests (synthetic data only)
  find_companies.py   command-line version
frontend/                browser UI: plain HTML, CSS and JavaScript, no external resources
packaging/               PyInstaller recipe and smoke test for the downloadable app
Dockerfile, docker-compose.yml   two containers: app and proxy
```

## License

MIT. See [LICENSE](LICENSE).
