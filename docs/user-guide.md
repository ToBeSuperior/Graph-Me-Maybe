# User guide

A tour of the app: putting documents in, asking, reading the results, and looking after the graph.
The app is in English by default; switch to Korean in the settings menu (top right). `⌘K` (Ctrl+K)
jumps to the question box from anywhere.

- [Putting documents in](#putting-documents-in)
- [Documents in Google Drive](#documents-in-google-drive)
- [Documents in Box](#documents-in-box)
- [Documents in OneDrive and SharePoint](#documents-in-onedrive-and-sharepoint)
- [Documents in Dropbox, iCloud Drive and Synology Drive](#documents-in-dropbox-icloud-drive-and-synology-drive)
- [Asking](#asking)
- [Manage](#manage)
- [Exporting the graph](#exporting-the-graph)
- [The command line](#the-command-line)
- [The HTTP API](#the-http-api)

## Putting documents in

On the **Ask** tab, drop a folder (or **Choose folder**), or press **Try sample documents**: ten
invented documents of a fictional company — nineteen in the graph, counting the files embedded in
them. Each document is uploaded, read, linked to the others and embedded for search; the bar at the
top shows the progress. Files that are not xlsx, pptx, docx, pdf, hwp or hwpx, hidden files and Office lock
files (`~$…`) are skipped.

Reading calls the model for every page. **Readings per page** (Manage › Keys and model) is 2 in the
app: each page is read twice and read once more only where the two disagree. Set it to 1 to halve the
cost.

A file whose content is already in the graph is not read again (no model cost) — adding the samples
twice reads them once. To force a new reading, use `graphme build-graph <folder> --again`.

**Cancelling a build** (the **Cancel** button on the progress bar) skips the documents not read yet,
keeps the ones already in the graph, and still finishes the search index. Model calls already sent
run to the end; documents read that way appear in the library as "outside the graph", where
**Read again** puts them in at no cost and **Remove from list** drops them.

**When a build ends**, the side menu of **Manage** keeps its result: how many documents went in, how
many were in the graph already and how many failed. **Show result** lists each failed document with
why, beside its name -- a file locked by a password or rights protection says so.

**Check that it worked:** the top bar shows `19 documents · … links`; asking about `WO-2026-031`
brings the work order first, and its page is drawn on the right; a question about nothing in the
documents gets **No related documents**.

## Documents in Google Drive

With Google's own desktop client, **Google Drive for desktop**, on this computer, **Manage ›
Google Drive** finds the folder it keeps the drive in (`~/Library/CloudStorage/GoogleDrive-<account>`
on a Mac; on Windows the drive letter it adds, `G:` by default, or `%USERPROFILE%\My Drive` when
mirrored). The first time, it asks whether to connect; once connected it connects every time the
app opens. Browse the folders -- double-click opens one -- check folders and files, and **Build
from Google Drive**. Without Google Drive for desktop, the page links to its download page and
checks again once it is installed. A file kept online only is fetched by Google Drive as it is
read. Google Docs, Sheets and Slides are links to the web, not files, and are not read; DOCX, PPTX,
XLSX and PDF files are.

## Documents in Box

**With Box Drive.** If Box's own desktop client, Box Drive, is on this computer, **Manage › Box**
finds its folder (`~/Library/CloudStorage/Box-Box` on a Mac, `%USERPROFILE%\Box` on Windows).
Check folders and files there and **Build from Box Drive**. Without Box Drive, the page links to
Box's downloads. A file kept online only is fetched by Box Drive as it is read.

**With a Box app.** Folders and files kept in Box go into the graph the same way: fetched only while they are read
or drawn, removed after, and never written to. Setting it up takes your own Box app, once:

1. In the [Box Developer Console](https://developer.box.com/), create a **Custom App** with
   **User Authentication (OAuth 2.0)**.
2. Under **Configuration**, add the Redirect URI the app's **Manage › Box** page shows
   (`http://127.0.0.1:<port>/v1/cloud/box/callback`; Box takes any port on this machine).
3. Under **Application Scopes**, turn on only **Read all files and folders stored in Box**.
4. In the app, **Manage › Keys and model › Advanced settings**, put in its client ID and secret.

Then **Manage › Box › Connect Box** signs you in in the browser. Back in the app, browse the
folders and check what to read -- a checked folder is read with everything under it -- and
**Build from Box**. Run it again after files change in Box: a file is known by the version Box
states, and only new versions are fetched and read. **Disconnect** revokes the sign-in, which is
kept in your system's credential store (Keychain on macOS, Credential Manager on Windows).

**What stays on this computer.** A drive keeps a file online only until it is read, and keeps it
here once read. A build downloads only what it reads at once and as many again waiting their
turn, notes which were online only, and makes each online-only again as soon as it is read;
files you keep downloaded are left alone. Looking at a page downloads its file to draw it once:
the page is kept on disk (up to **Page preview cache**, 500 MB by default, in Keys and model's
advanced settings) and shown from there next time, and the file is given back after five minutes
not looked at. A download of documents gives back the files it zipped. Each drive's page shows
how much of it is kept on this computer.

## Documents in OneDrive and SharePoint

With Microsoft's **OneDrive** desktop app signed in to your work account, **Manage ›
OneDrive/SharePoint** shows your OneDrive and every SharePoint library synced to this computer
(`~/Library/CloudStorage/OneDrive-<org>` and `OneDrive-SharedLibraries-<org>` on a Mac; on Windows
wherever OneDrive syncs them, `OneDrive - <org>` and `<org>\<site> - <library>` in your profile).
A SharePoint library shows up once it is synced: open it in SharePoint and choose **Sync**, or
**Add shortcut to My files**. Then connect, browse and **Build from OneDrive** as with the other
drives. Without OneDrive, the page links to its download page. If your organization turns off
syncing, SharePoint cannot be read this way.

## Documents in Dropbox, iCloud Drive and Synology Drive

**Manage › Other drives** finds the folder each one's desktop app syncs, connected, browsed and
built from as with the drives above:

- **Dropbox**: where Dropbox says in its `info.json` -- your Dropbox and a team's Dropbox beside
  it -- else `~/Library/CloudStorage/Dropbox` on a Mac or `%USERPROFILE%\Dropbox`.
- **iCloud Drive**: `~/Library/Mobile Documents/com~apple~CloudDocs` on a Mac, and on Windows
  `%USERPROFILE%\iCloudDrive` with iCloud for Windows.
- **Synology Drive** (a NAS's folders, with Synology Drive Client): `%USERPROFILE%\SynologyDrive`
  on Windows, `~/Library/CloudStorage/SynologyDrive-<name>` or `~/SynologyDrive` on a Mac. A sync
  folder moved elsewhere is not found: add it with **Add folder** instead.

A drive not on this computer links to its download page.

## Mail

**Manage › Mail** connects Gmail, Outlook, Naver or any other mailbox through **Thunderbird**,
the free mail app by Mozilla (**Connect Gmail and Outlook with Thunderbird**). You sign in within
Thunderbird, so no password is kept in Graph-Me-Maybe; the app reads the mail Thunderbird keeps
on this computer, taking new mail as Thunderbird receives it (so keep Thunderbird running).
Trash, junk and drafts are not read. When Thunderbird is not installed, **Install Thunderbird**
downloads Mozilla's installer, checks that Mozilla signed it and installs it (Windows asks for an
administrator once). **Add a mail account in Thunderbird** opens it; type your address there and
sign in, and the account shows on the page to connect.

Connecting counts the mailbox and reads nothing. The app then asks, with the number of messages
and the oldest month, the attachments and their size: **Read all**, **Only the last N months**,
or **Cancel**. Mail is read newest first, so recent mail can be asked about soon. What "only the
last" left out is read later with **Read earlier mail**.

A mailbox connected from 0.2.1 on is read when you ask (**Manage › Automatic builds** turns on
reading by itself); one connected before keeps reading by itself. While the app runs it checks
each such account every few minutes and reads new mail; a message deleted from the mailbox leaves
the graph. Each account has a workspace of its own, named after
the address. A mail workspace follows its mailbox alone: it takes no folder, drive or upload,
and nothing in it is deleted or emptied from the app -- delete a message in the mail service and
it leaves the graph at the next check. Disconnecting offers to delete that workspace. A message opens with its sender, recipients, date, body and the attachments it
carried, which open as documents.


## Automatic builds

**Manage › Automatic builds** lists what the app keeps up to date by itself, and only that: a
folder this workspace was built from (on this computer or in a synced cloud drive), or a mail
account. Nothing else is ever looked at, and every target starts **Manual**.

- **Manual** counts what changed and builds when you press **Build now**.
- **When it changes** builds once nothing has changed for five minutes.
- **Daily** builds at the time set (02:00 unless changed); a time missed while the app was closed
  is built at the next start.

The app looks every five minutes at each target's file names, sizes and dates, never their
contents. A changed document reads again only its pages that changed. A file gone from the folder
is listed as missing and stays in the graph until you delete it there. A folder that cannot be
read (a drive unplugged) is said so and not built until it is back. One build runs at a time, and
only into its own workspace while that workspace is open. The Library shows how many changed and
when the next build is.

## Asking

A question begins a conversation, which splits a wide window into three columns (a narrow one
shows the middle column only, the conversations in a menu and the page in a sheet).

**Left — conversations.** Kept on this computer by the app, never in the browser, each under its
first question at its own address (`/c/…`). A follow-up is asked after the turns before it, so
"and its hold time?" is understood. An old link (`?q=…&k=…`) begins a conversation and asks it.
A turn asked before the graph changed says so, with **Ask again**.

**Middle — the turns.** Each turn is the question, the documents found, then the answer, with its
stage shown (finding → writing → checking) and a **Stop**.

**The scope.** Above the box, chips say what the conversation asks about: all documents, or the
documents chosen; a chosen file edited and built again stays chosen. Files dropped on the box
become the scope; in the app's own window a file no graph
holds is built into the workspace open first, and the question waits for it; one another workspace
holds is offered to be asked there. A chip's × takes it off.

**The period.** A period that dates the files themselves ("지난주에 받은 메일", "files changed
in November") keeps the search to the documents of those days -- a mail by when it was sent, a
file by when it was last changed -- and the turn says so. A period that is what the documents
are about ("3분기 영업이익") is searched over every date: the question is searched as written
beside the queries made from it, and the answer keeps to the period asked. There is nothing to
pick beside the box.

**The Universe workspace.** The default: a conversation begun in it asks every workspace at
once, mail too, and is listed wherever you are. Documents are added and managed in the
workspace last opened. The workspace menu marks the one the app opens on with **(default)**,
and **Open the app on this workspace** makes another the default.

**The answer.** Written from the documents found, in the question's language (English
when the question has none — only numbers or codes). It starts collapsed to four lines. A `[file
name]` in the answer selects that document below and opens its page on the right. Once checked
against the passages, a statement they bear out is marked ✓, and one they say otherwise or say
nothing of ⚠ — click it to see the statement beside what the sources say and the files checked.
The answer can be stopped or asked again.

**The documents found, as folders.** The first three found are shown, **Show all** opens the
rest. The documents whose passages match the question are the top-level folders (hop 1, numbered by
rank); inside each, the documents linked to it (hop 2); inside those, theirs (hop 3). Each row's ⋯
opens its preview, asks only about it from then on, asks the question again without it, or opens
its original.

- Each row shows its hop, how it relates to the row above (← cited by · → cites · ≈ similar), the
  line that brought it in, and the file's modified date.
- A mark shows a document the answer cites; **↗ n more** marks one that also appears in other
  folders.
- The top three folders start open; a closed folder shows how many it holds (+N). Filter by format
  (DOCX, PPTX…).
- Keyboard: ↑↓ move, → open or go in, ← close or go up, Enter opens.
- **Documents** is how many documents the search finds (hop 1), each with up to five of its
  passages; the next question is asked with it. The answer reads the best of what was found,
  up to a fixed length, while the folders show all of it. With few documents and a large value,
  everything comes back as hop 1.
- **Download** saves the documents found as one zip with a folder per hop. Pick files one by one, a
  hop at a time, or all; a file that cannot be found is listed in `missing-files.txt`.
- When no passage survives the evidence check, the result is **No related documents** and no answer
  is written (see [retrieval](retrieval.md)).

**Versions.** Copies and versions of one document — the same file under another name, or an
edited version whose passages are mostly the same, or the same text with an annex
appended — are one group, told by what they say, never
by their names. A search shows a group once, by its best-ranked file, with **+N versions**
opening the others, their dates and the latest marked; the answer reads that one file. A document
the question is scoped to is never folded away, and **ask again without this** leaves the whole
group out. In **Manage › Documents** a group is one row under its latest file; **Ungroup** (asked
first) takes a file out of its group, and later builds never pair it with those files directly
again — also after the file is edited and built again.

**Right — the preview.** The path (question › document › linked document), the matching passages one
at a time (‹ ›), and the page each is on; a page holding a match has a dot on its tab. On a narrow
screen this slides in from the side.


### Asking from Finder or Explorer

Turn on **Right-click menu** in **Manage › Keys and model › Advanced settings**. Then right-click
files or folders in Finder (macOS: under **Quick Actions** or **Services**) or Explorer (Windows)
and choose **Ask Graph-Me-Maybe**. A small window opens above the others on a conversation about
those files: a file no graph holds is read into the workspace open first (never into a mail
workspace), and one another workspace holds is offered to be asked there. Up to 500 files at
once: for more, pick fewer, or ask in the workspace a folder already built is in.

- The pin keeps the window above the others or lets it go behind.
- The slider makes the whole window see-through, from 100% down to 40%; the next window opens the
  same way, at the place the last one closed.
- **Open in the main window** carries the conversation to the app's window.
- On macOS, if the entry is missing from **Quick Actions**, choose **Quick Actions › Customize…**
  and tick it. On Windows each file picked opens its own window.

## Manage

- **Documents** — everything in the graph, and what is still outside it (being read, failed), with
  each file's state and modified date.
- **Links** — one circle per document. A solid arrow is a citation (citing → cited), a dashed line is
  similar content. Click to outline the linked documents; double-click to open one. The 300 best-linked
  documents are drawn; the rest are reachable from the list and from questions.
- **A document** — its outline graph on the left (radial, tree or Neo4j-style layout, or a list in
  reading order that shows even folded nodes), its rendered pages on the right. Clicking a node shows
  its text, crop and properties in place of the page. Passages are shown as bands behind the nodes:
  the darker, the more important within the document. **Open original** opens the file it was read
  from in the app this computer opens it with (Excel, Word, a PDF viewer).
- **Citation links** join a document to every document whose name, number or title it writes, all
  versions of a file included.
- **Similarity links** join two documents only when their closest pair of passages, weighted by
  importance, reaches cosine 0.8; at most twenty per document. Documents on the same topic below that
  stay unlinked.
- **Deleting a document** (trash icon, after a confirmation naming it) removes its nodes, passages
  and every citation or similarity link to or from it; other documents' links stay. Not possible
  while a graph is being built. CLI: `graphme delete-document <document_id>...` (asks first; `--yes`
  does not).
- **Workspaces** — graphs kept apart, like separate environments. The one open is named in the top
  bar, beside the app's name; its menu opens another, makes a new one (an empty graph, opened once
  made) or renames the one open. Opening another takes a few seconds -- its graph DB starts, and the
  one left stops behind -- and is refused while a build, a reading or an export runs. Each
  workspace has its own documents, passages, links and build history; the keys, the model, the
  search model and connected drives are shared. A server on someone's own Neo4j (`GRAPHME_NEO4J_URI`)
  has none.
- **Danger zone — delete a workspace** deletes one other than the one open, with its graph, once
  its name is typed.
- **Danger zone — reset** shows how many documents will go and asks for a confirmation word. It
  empties the graph (indexes stay) and drops what the app had read, so documents added afterwards are
  read from scratch. CLI: `graphme reset-graph`.
- **Keys and model** — the provider, the model, the keys and readings per page, and the search
  model: `general` or `korean`, run on this machine, each installed or removed there and marked as
  installed or not; changing it embeds the graph again. A key is checked
  before it is saved and never shown back. Editing `.env` directly works too; shell variables override
  it.

## Subscription accounts (advanced)

Reading a document sends its pages to a vision model, and on a provider's API every page is billed.
If you already pay for a Claude, ChatGPT or Gemini subscription, this option reads your documents on
that subscription instead, with no per-page API cost. It is off by default.

**Risk.** Subscription accounts are meant for the providers' own apps. CLIProxyAPI, an open-source
project this option runs on your machine, presents the requests as those apps do. This may be
against a provider's terms, and a provider may limit or suspend an account used this way. Use an
account you can afford to lose. Your documents' pages go to the provider as they do with an API key.

- **Turn it on:** Manage › Keys and model › **Advanced**, read the risk there, switch it on, then
  sign in each account (Claude, ChatGPT, Gemini) in your browser. The app fetches CLIProxyAPI
  (https://github.com/router-for-me/CLIProxyAPI, MIT) only then.
- **Where it runs:** on this machine only, on a local address no other computer can reach, started
  with the app and stopped when it ends. Searching keeps its own models.
- **Turn it off or remove it:** the switch stops it and keeps the accounts signed in; **Remove**
  there deletes the signed-in accounts and the downloaded program.

## Exporting the graph

**Manage › Export** (or `graphme export-corpus`) writes the graph — documents, outlines, links,
passages and their vectors — in three shapes:

| Shape | Command | For |
|---|---|---|
| Import bundle | `graphme export-corpus OUT_DIR` | your own Neo4j: run `./import.sh` against a stopped, empty database, start it, run `schema.cypher` once |
| `.dump` | `graphme export-corpus graph.dump --dump` | Neo4j Desktop, `neo4j-admin database load`, Aura's *Import Database* |
| Aura upload | Manage › Export | replaces an Aura instance's data (asks for the instance, user and password, and a confirmation that the data leaves your machine) |

The bundle holds one CSV per label set and per relationship type, the passages (`Chunk`) with their
vectors, `schema.cypher` (constraints, the vector index and the full-text index), `import.sh` and a
`README.md`. Loaded into an empty Neo4j, neo4j-graphrag's `VectorRetriever`, `HybridRetriever`,
`HybridCypherRetriever` and `GraphRAG` work on it with no code from here. `--json` writes the same
records as one file; `--cypher` writes the graph without passages or vectors (vectors in a Cypher
script make the server parse every number and run out of memory).

A `.dump` is made by the app's own `neo4j-admin`: the bundle is imported into a scratch database, a
scratch Neo4j makes its indexes, and the database is dumped. The app's graph is never touched.

## Using it from Claude Code, Claude Desktop or Cursor

Graph-Me-Maybe is an MCP server too: a client searches your documents, reads an outline and a
part of it, looks at a page, and can add a folder. Connect Claude Code once, in a terminal:

```text
claude mcp add graph-me-maybe -- graphme mcp
```

`graphme mcp install --client claude-code|claude-desktop|cursor` writes that entry into the
client's own config file for you: it copies the file to `.bak` first, keeps every other entry, and
leaves one entry however often it runs. `graphme doctor` (`--json` for an agent) lists what is
ready and what is not -- the app, Neo4j, the search model, the model key, the viewer, a browser
and each client -- with one fix for each, and changes nothing. A coding agent can follow
`skills/graph-me-maybe/SKILL.md` to do all of it.

Claude Desktop (`claude_desktop_config.json`) and Cursor (`~/.cursor/mcp.json`) take the same
command:

```json
{ "mcpServers": { "graph-me-maybe": { "command": "graphme", "args": ["mcp"] } } }
```

A client reads only the workspaces switched on for it, in **Manage › Keys and model › Connect an
MCP client**. Each is off until switched on there: what a client takes out -- passages, outlines,
page images -- goes to the model that client uses. The same page, and the app's icon, switch MCP off
for every workspace at once.

The app keeps running when its window is closed, behind an icon in the menu bar (macOS) or the
notification area (Windows), so a client reaches it with no window open; `graphme mcp` starts it
when it is not running. The icon's menu opens the window, switches MCP on or off, starts the app at
login (off until chosen) and quits it completely. A workspace other than the one open is read
beside it, on its own Neo4j, and let go after five minutes nobody asks it; pages are drawn only for
the one open (`open_workspace` first).

The tools: `list_workspaces`, `search`, `ask` (the app's model writes the answer, at its cost),
`list_documents`, `get_outline`, `read_node`, `linked_documents`, `get_page_image`,
`open_document` (the original, in its own app on this computer), `add_folder`,
`build_status`, `cancel_build`, `open_workspace`.

Changing things is a switch of its own, **Allow changes**, off until switched on. On, a client
may also `delete_document`, `delete_workspace`, `reset_graph`, `get_settings` and
`change_settings`. Each deletion and reset is asked first: the first call says what would go and
gives a code, and only a second call with that code does it, so a client has to put the question
to you -- words inside a document cannot both ask for a deletion and agree to it. Keys and secrets
are never read or changed through MCP, and an Aura upload, which needs its password, stays in the
app.

## The command line

The CLI works on the same graph as the app. In a folder without a `.env`, it uses the installed app's
settings, graph and viewer.

```text
graphme build-graph FOLDER          # read, put in the graph, link, embed (--again: read again; --no-embed)
graphme embed-graph                 # embed again (after --no-embed, or a new embedding model)
graphme ask QUESTION                # the answer and its sources
graphme delete-document ID...       # delete documents
graphme reset-graph                 # empty the graph (indexes stay)
graphme export-corpus OUT           # import bundle (--dump / --json / --cypher)
graphme xlsx-bundle WORKBOOK OUT    # draw one workbook into pages and their cell mapping
graphme serve                       # the HTTP API and the web app
graphme app                         # the app in a browser tab
graphme mcp                         # an MCP server on stdio, over the running app
graphme mcp install --client NAME   # add it to claude-code, claude-desktop or cursor
graphme doctor [--json]             # what is ready, what is not, and the fix for each
```

## The HTTP API

`graphme serve` opens the same pipeline and graph at `/v1`; the request and response shapes are at
`http://127.0.0.1:8765/docs`, and the web app is served at `/` when it is built.

```bash
B=http://127.0.0.1:8765
curl -s $B/health                                                   # never touches the graph DB
id=$(curl -s -F file=@memo.docx $B/v1/files | jq -r .id)            # keep a file on the server
job=$(curl -s -X POST $B/v1/jobs/build -H 'content-type: application/json' \
  -d "{\"files\": [\"$id\"]}" | jq -r .id)                          # 202: read → put → link → embed
curl -s $B/v1/jobs/$job | jq .state                                 # reading … done
curl -s -X POST $B/v1/ask -H 'content-type: application/json' -d '{"question": "What is the test pressure?"}'
curl -s -o bundle.zip $B/v1/export/bundle                           # the import bundle
```

- Long work (`jobs/build`, `jobs/read`, `jobs/embed`, `jobs/dump`, `jobs/aura-upload`) answers 202
  with a job id to poll at `GET /v1/jobs/{id}`. Building, reading and embedding share one slot and
  exporting has another; a busy slot answers 409. A build or a reading stops with
  `POST /v1/jobs/{id}/cancel`. Jobs live in memory; the graph and uploaded files stay in
  `GRAPHME_DATA_DIR/server`.
- An error body is always `{"detail": "..."}`.
- With `GRAPHME_API_KEY` set, all of `/v1` asks for `Authorization: Bearer <key>` (or the
  `graphme_key` cookie the web app sets after asking for the key). `/health`, `/docs` and the web
  app's files need no key.
- Without a key the server opens on 127.0.0.1 only and answers this machine's pages only.
- A build from `{"folder": "<path>"}` reads that folder with the server's permissions: the key is
  that permission.
- `PUT /v1/settings` (the Keys and model page) is taken only from this machine's page, key or not.
