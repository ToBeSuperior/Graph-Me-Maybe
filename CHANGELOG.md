# Changelog

This project follows the [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) format and uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.2.17] - 2026-12-07

### Added

- While the Universe workspace is open, the library and the map hold every workspace's
  documents, each naming its workspace; a document of another workspace opens to be read.
- MCP: a document found in another workspace is read without naming its workspace, from the
  workspaces MCP may read; held by more than one, the tool asks which.

### Changed

- A period that dates the files themselves ("mail I got last week", "files changed in
  November") keeps the search to the documents of those days; a period that is what the
  documents are about ("third-quarter revenue") is still searched over every date.
- MCP: `search` takes its question as `query`.
- **Stop** stops the turn: an answer not yet shown is not kept, and one not yet asked for is
  not asked. The stopped turn can be written again with **Write answer**.
- A conversation is listed once a question is asked in it.
- The follow-up box starts at the number of documents the conversation was asked with, also
  when the conversation is opened again.
- **Build now** with nothing changed says the target is up to date instead of failing.

### Fixed

- A Universe question no longer puts the first result of an unrelated workspace at the top:
  every workspace's results are fused by how near they are to the question, in each document
  language it was searched in.
- The day a file was changed is read on this computer's clock, the clock a question's period is
  read on, and the answer counts a period like "this week" from the day it is asked.
- A new, empty workspace no longer shows a build.
- A document deleted from its page is not asked for again.
- MCP: `get_outline` lists each part's items in reading order.
- The settings and reset pages name the app instead of "this demo".

## [0.2.16] - 2026-12-03

### Added

- The Universe workspace asks every workspace at once, mail too. It is the workspace the app
  opens on by default, marked **(default)** in the workspace menu, and **Open the app on this
  workspace** makes another the default. While it is open, documents are added and managed in
  the workspace last opened.
- Conversations are listed by workspace, the Universe's first, the latest five of each with the
  rest behind **…**. The conversation column folds away, and a conversations button lists them
  where there is no column and in the small window.
- The small window opens from the top bar and from the menu bar icon's **Open a small window**,
  on the conversation open or a new one, and picks the workspace a new conversation asks.
- The paperclip picks files to ask about, as dropping them does.

### Changed

- The period picker and the **All documents** chip are gone: every date is searched, and a
  period the question names steers the search.
- The marks on a previewed page paint a passage once and ring it outside its words, so marks
  side by side no longer overlap or cross the text.

### Fixed

- A spreadsheet chart's source box and crop cover the whole chart, not only the cell it starts
  in.
- A conversation's chosen documents are named from the workspace it asks, and a document found
  in another workspace previews from it.

## [0.2.15] - 2026-12-02

### Changed

- A question searches every date by default, and the period picker opens on All dates. A period
  the question names ("3분기 영업이익", "last month") no longer keeps the search to documents
  saved then: the question is searched as written beside the queries made without the period's
  words, so the period still steers what is found. A period chosen in the picker keeps the
  search to its days as before.

## [0.2.14] - 2026-12-02

### Fixed

- A table is one node. A PDF table's header row written above its first rule is its first row,
  not loose words after it; a table a rule splits into groups of rows on the same columns is
  read as one; and pieces the page shows as one table are joined into it, rows in order.

## [0.2.13] - 2026-12-02

### Fixed

- A picture with no words of its own is sent beside its description in the passage, not at the
  passage's top.
- The answer is told that the pictures in its context are part of it, to read a value from a
  chart, table or diagram the words leave out and cite the file it stands in.

## [0.2.12] - 2026-12-02

### Changed

- An answer is sent every picture of the passages it reads, each where it stands in the text,
  instead of the first sixteen in rank order.
- A picture is chosen, not deleted: the page reading says which pictures show something the
  words do not, and only those are sent with an answer. Decoration stays in the graph and in the
  preview, and the words printed on it stay searchable.
- A photograph drawn as strips or tiles is kept and sent as one picture, which also stores less.

### Fixed

- A page of decorative strips no longer sends hundreds of pictures with one answer.
- A scanned page stored as tiles is shown as the whole page.
- Charts whose title is set as text are sent with the answer that finds them.

Documents read before this version get these when they are read again.

## [0.2.11] - 2026-12-01

### Changed

- Graph-Me-Maybe is open source under the Apache License 2.0 (it was PolyForm Noncommercial).
  `THIRD_PARTY_NOTICES.md` names what the installer fetches and the dependencies under other
  licenses, among them PyMuPDF (AGPL-3.0).
- The README says what the app does, what to try on the samples, and how to sign in with a key
  or a subscription.

### Added

- The home box has the period picker the chat box has.
- Each mail account on the Mail page says how it reads mail.

### Fixed

- A mail's sent date is shown in local time.
- Attachments show under a mail folded into a version row.
- A file found again after it moved is dated as the file is now.
- Automatic builds in a mail workspace says the mailbox keeps it up to date; the links map's
  legend names replies.

## [0.2.10] - 2026-12-01

### Fixed

- On Windows, Manage › Mail installs Thunderbird: the downloaded installer was refused as not
  signed by Mozilla every time. Saying no to Windows' administrator prompt is now said as such,
  and the button asks again.
- The Mail page stops saying it waits for Thunderbird once the account is connected, or once
  Thunderbird is only started, and says a failed install in the page's own words.

## [0.2.9] - 2026-12-01

### Added

- Mail is connected through Thunderbird, the free mail app by Mozilla: Manage › Mail installs it
  when it is not there (Mozilla's installer, checked to be signed by Mozilla) and opens it to add
  a Gmail, Outlook, Naver or any other account; the account then shows on the page to connect.
  No password is kept in Graph-Me-Maybe.
- A Thunderbird account reads new mail by itself. When the app starts, a closed Thunderbird is
  started in the background; the Mail page says when it is closed, and offers once to start
  Graph-Me-Maybe when the computer starts.
- A question can be kept to a period: choose it beside the box (the last week, month, three
  months or year, or two days), or name it in the question ("last month", "지난달", "the third
  quarter of 2025"). The turn says which days it kept to, with a way to search every date.
- In a mail workspace, a reply is linked to the message it answers: searching one brings the
  others of its conversation, and the map draws the link. The document list shows a
  conversation under its first message and an attachment under its mail.

### Changed

- Gmail and Outlook are no longer connected by signing in from the app, nor any mailbox by
  server and app password. An account connected that way says to connect it again through
  Thunderbird.
- A message is dated when it was sent, and an attachment as its mail, instead of when they were
  read in.
- A table with few pictures in it is read from its words, with no description written for it:
  builds make fewer model calls. A heading spanning several columns is said once, and a row
  label spanning several rows names each of them.
- Page breaks are read as often as each page is, and builds hold less in memory.

## [0.2.8] - 2026-11-30

### Added

- Manage › Keys and model has an Advanced section for subscription accounts: after acknowledging
  the risk, documents are read on a Claude, ChatGPT or Gemini subscription instead of an API key.
  It is off by default; the app fetches CLIProxyAPI, runs it on this machine only, and each
  account is signed in from the page and can be signed out or removed.

### Changed

- Picking a document on the links map, flat or in 3D, colours every document reached from it
  through links and similarities, and the ties among them, not only the documents next to it.
- Embedding passages for search, after a build or on its own when another workspace or search
  model is opened, says how long it has left.
- The app reads each page's outline once, as `build-graph` does, instead of twice with a third
  call to choose: a build makes fewer model calls and finishes sooner, with outlines as close to
  each other as two builds of the same file are. `GRAPHME_HIERARCHY_READINGS=2` brings the
  second reading back.
- Pages the app has already read are read again once after this update: a saved page reading
  is kept by how many readings a page takes, and a page now takes one.
- A page's picture crops are saved at the same time instead of one after another: a document
  with many pictures is done sooner.
- The MCP tools tell an assistant to search several times -- each part of a broad question,
  other keywords and synonyms, a document number or title -- and to put the results together,
  so one question reaches more of the documents and more kinds of them.

## [0.2.7] - 2026-11-29

### Changed

- On Windows, the "Ask Graph-Me-Maybe" window has no frame, as the app window has none: its
  header is the title bar, dragged to move the window, with minimize, maximize and close.
- While dropped or picked files are put in the graph, a turning mark stands beside how many are
  done, so a first document still being read does not look stopped.

### Fixed

- "Ask Graph-Me-Maybe" picked while the app's graph is still starting waits for it, where the
  window did not open.
- A document the model server would not read -- the key refused, or the model not there -- says
  so and where to fix it, where it was called damaged.
- Files dropped on a conversation, or picked for "Ask Graph-Me-Maybe", whose build failed say
  why, where the small window said only that the graph held none of them.
- After an upgrade by `pip` or `uv tool upgrade`, the app fetches the web app of its own version
  instead of keeping the last version's pages, which did not match the new server (no
  conversation view, settings shown by their variable names). The viewer is fetched again the
  same way once a release has named its version.
- On Windows, many files picked at once for "Ask Graph-Me-Maybe", or a slow machine, open one
  window: the window waits until no more picked files arrive, not a fixed moment.
- On Windows, the mini window no longer forgets its place or transparency when the file holding
  them is read while being written.
- On Windows, `graphme mcp install` registers the `graphme` it was run from, not the first one
  on the PATH.
- `graphme doctor` says why when the settings as a whole are invalid (an unknown provider),
  where it named nothing.

## [0.2.6] - 2026-11-29

### Changed

- In the 3D links map the wheel draws near to what the pointer is on rather than to the middle of
  the view, and the point the sky turns about follows it there. Picking a document makes it that
  point and frames it with every document tied to it; letting go leaves the camera where it is.
- Every document in the 3D links map is the same glowing sphere; only its colour says its kind:
  red for PDF, blue for DOCX and HWP, green for Excel, purple for PowerPoint, light grey for mail (the 2D map
  and its legend use the same four).
- The 3D links map names no document until one is picked; then it and the documents tied to it
  show the first seven characters of their names.

## [0.2.5] - 2026-11-29

### Added

- The links map can be drawn in 3D as a sky that turns slowly until you take hold of it: each document a body whose shape and colour
  say its format (a ringed planet for PDF, a glass cube for Excel, a cut gem for PowerPoint, and so
  on), light running along each citation, the best-linked documents named. It is the default where the computer can
  draw WebGL; 2D stays one click away and is remembered. Picking a document, in 2D or 3D, opens
  its own outline graph beside the map, and in 3D the camera flies to it, its neighbours are
  named and unrelated documents fade. The 3D view stops drawing when idle or hidden, so it costs
  nothing at rest.

- While a build reads, the app says about how long it still has to go, told from its pace since
  every document was found.

- The server's log says every minute how many model calls and tokens it has used since it
  started, as the answers report them.

### Changed

- A page with no picture, table or chart, no lines drawn (PDF) and no words set side by side is
  no longer asked which of its parts form one figure: there is nothing to group. Worksheets are
  always asked.
- A folder build starts reading documents as soon as it finds them, instead of after the whole
  folder has been looked through; a cloud drive's large folder no longer shows nothing for minutes.
- Folders are looked through several at a time, so a cloud drive (Box Drive, Google Drive) that
  answers each folder slowly is walked several times faster.
- A build reads the files already on this computer first, and those a cloud drive keeps online
  only after, so its readers are not all left waiting on the drive's downloads.
- A file the graph already holds, read from the same place and not changed since, is passed
  over without being opened: on a cloud drive, a rebuild no longer downloads every file again.
- Folders of installed code (`node_modules`, `__pycache__`, `site-packages`,
  `bower_components`) are not looked into: they hold no documents of yours.

### Fixed

- Cancelling a build while it is still looking through a folder stops it.

## [0.2.4] - 2026-11-24

### Fixed

- On Windows, two writes of one settings file at the same moment no longer fail: the second
  waits for the first.
- A question asked of chosen documents scores every passage of theirs, so one ranked far down
  the whole graph is no longer missed, and it no longer searches the whole graph first.
- A watched folder's settings are never written over with an empty list because `watch.json`
  could not be read for a moment.
- A vector kept for a passage is used again only for the same provider and address it was made
  with. Vectors kept before this are made again once, when their documents are built again.

### Changed

- Opening the app reads one hash a passage, not every passage's text, to clear vectors no
  longer used.
- Grouping versions reads only the documents built since, and those sharing a band with them.
- Watched folders ask the graph once a check, not once a folder; choosing a folder no longer
  holds up the other watch requests while it is looked through.
- The conversation list reads only each conversation's title and dates.

## [0.2.3] - 2026-11-23

### Fixed

- A daily build of a watched folder waits until its files have stopped changing for five
  minutes, as a build on change does, so a file still being copied is not read half written. A
  daily build that failed is tried again once the files change, not only the next day.
- An unreadable `watch.json` is kept aside as `watch.json.bad` instead of being written over,
  so the watched folders it listed are not lost.
- A sentence of an answer citing a file the answer was not given is no longer marked as
  supported.
- A Korean word asked with a particle (`보증금은`) also finds the word with another particle or
  none.
- Identical copies in one build are read once: the second waits for the first and takes its
  reading.
- Which of several copies changed at the same moment is the latest no longer changes from one
  build to the next.
- Chinese and Japanese text is counted closer to its real size when an answer's passages are
  fitted to its budget.
- A sentence citing a linked document read with a passage is marked as supported, and a
  citation written after the full stop counts for the sentence before it.
- A Korean word with a longer particle (`보증금으로`, `회의에서는`) is also asked without it.
- A file that failed inside a finished build of a watched folder is tried again, not taken as
  built.
- Pages read for a build that was cancelled or failed are kept for a week, so trying it again
  does not pay for them again.
- Choosing documents to ask stops looking once more than 500 files are found, and an
  online-only file read to know its content is given back to the cloud.
- A turn stopped part way keeps its place in the conversation, leaving the page while an answer
  is written no longer stops it, and another turn's buttons wait until it is done.
- `graphme mcp install` replaces an older URL-style entry instead of mixing the two, and counts
  an entry as installed only while its program is still there. `graphme doctor` finds an entry
  `claude mcp add` wrote for one project, and reports an unreadable `.env` instead of stopping.
- On Windows, **Ask Graph-Me-Maybe** on several selected files opens one window with all of
  them, as on macOS.

### Security

- Choosing documents to ask and changing a conversation take requests from this machine's own
  pages only, as the watch and settings routes do.

### Changed

- An answer citing no file is not checked, which saves a model call.
- A question reads the version groups and the documents it names once, not once for finding and
  again for writing.
- A document and the same text with an annex appended are now one group of versions, as an
  edited copy is; a page quoted inside a longer report still stands apart. Every space is
  grouped again on its next build.

## [0.2.2] - 2026-11-22

### Added

- `graphme doctor` (`--json` for a coding agent) lists what is ready and what is not -- the app,
  the graph database, the search model, the model key, the viewer, the browser and the MCP
  connection of Claude Code, Claude Desktop and Cursor -- each failure with its fix. It only
  reads, and never prints a key.
- `graphme mcp install --client claude-code|claude-desktop|cursor` adds Graph-Me-Maybe to that
  client by the absolute path of its command, keeping every other entry and a `.bak` of the file.
- `skills/graph-me-maybe/SKILL.md`: the steps a coding agent follows to install the app, fix what
  the doctor reports and connect itself.
- Copies and versions of a document are grouped by what they say -- the same file under another
  name, or a version whose passages are mostly the same -- never by their names. A search shows a
  group once, by its best-ranked file, with **+N versions** opening the others, their dates and
  the latest marked; the answer reads that one file. The library shows a group as one row under
  its latest file, and **Ungroup** (asked first) takes a file out of its group: later builds never
  pair it with those files directly again. A document you scope a
  question to, or leave out of it, is never folded away.

### Fixed

- **Ask again without this** leaves out the whole group: the other versions of the file no
  longer stand in its place.
- A file edited and built again keeps what you attached to it: a conversation scoped to it
  still asks it (and now names its new reading), and a file you ungrouped stays apart from
  that group.
- **Ask Graph-Me-Maybe** on a folder of more than 500 files says so at once, rather than reading
  every file (and downloading every online-only one) before the window opens.
- The menu-bar icon no longer reads the whole graph every 3 seconds: it shows what the last look
  at the watched folders found. A finished build of a watched folder's changes shows nothing
  changed at once.
- A turn asked again -- **Ask again**, **Retry**, **Search wider** -- leaves out what that turn
  left out; a saved turn records it (`ThreadTurn.exclude`).
- A turn whose reply arrives cut off shows the turn the server kept, without a reload.
- `POST /v1/watch/{kind}/{target}/build` takes requests from this machine's own pages only, as
  the other watch and mail routes do.

## [0.2.1] - 2026-11-22

### Added

- **Manage › Automatic builds**: choose folders this workspace was built from, or mail accounts,
  to be kept up to date by themselves -- manual (counts changes, **Build now**), when they change
  (after five quiet minutes) or daily at a set time. Only chosen targets are looked at, by file
  names, sizes and dates; a file gone from its folder is listed as missing, with a delete button,
  and stays in the graph until deleted.

### Changed

- An edited document reads again only the pages that changed; the others reuse what was read,
  and a passage whose text is unchanged keeps its embedding. The build result says how many
  pages were read again. Changing the model or provider reads every page again.
- A mailbox connected from now on is read when asked; mailboxes connected before keep reading by
  themselves.

## [0.2.0] - 2026-11-22

### Added

- Ask is a conversation. Each question begins one, kept on this computer and listed on the left
  at its own address; a follow-up ("and its hold time?") is asked after the turns before it. The
  documents found sit inside the conversation as folders you can open, narrow to (**Ask only
  this**) or leave out once (**Ask again without this**), and the page stays on the right.
- Each statement of an answer is checked against the passages found: ✓ when they bear it out, ⚠
  when they say otherwise or nothing, with what they do say.
- Files dropped on the question box become what the conversation asks about; a file no graph
  holds is read first, and one another workspace holds is offered to be asked there.
- Right-click files in Finder or Explorer and choose **Ask Graph-Me-Maybe**: a small window above
  the others asks about them, with a pin and a see-through slider (40–100%). Turned on in
  **Manage › Keys and model › Advanced settings**.
- The HTTP API streams a turn as it goes (`searched`, `answered`, `checked`, `saved`) and keeps
  conversations under `/v1/threads`; `/v1/ask` streams too when asked for `text/event-stream`.

### Changed

- A document linked to the ones found now competes on its own passage: when it matches the
  question better than a document found directly (counted down by `GRAPHME_LINK_DISCOUNT`, 0.85
  a hop), it is ranked among them.

## [0.1.77] - 2026-11-19

### Changed

- The document viewer moves to 0.89.11: combo charts with columns on a hidden secondary axis,
  smoothed-line axes and one-cell worksheet pictures are drawn by the viewer itself, and a
  chart with no colour or frame of its own is drawn the way Excel draws it.

### Fixed

- On a Mac, a folder the app is not allowed to read (iCloud Drive, for one) now says where to
  allow it, in Privacy & Security, instead of failing without a reason.
- Finder's folder icon file and files a Mac marks hidden are no longer listed in a drive or read
  by a build.

## [0.1.76] - 2026-11-18

### Fixed

- A Hangul document's pages after the first are no longer clipped by the first page's boxes:
  a landscape table is printed whole, and its cells are no longer left empty.
- A table cell of several lines in a Hangul document is no longer read twice.
- A Hangul paragraph holding Hangul's own double brackets (『 』) is no longer read twice, once
  from the page and again on the pages after the print.

## [0.1.75] - 2026-11-18

### Changed

- A mailbox of up to 1,000 messages and 100 attachments is read as soon as it is connected; a
  larger one is still asked about first (all of it, or only the last months).
- Connecting a mailbox returns once the login is checked; the mailbox is counted behind it,
  and the Mail page shows how many messages are counted so far.

### Fixed

- The files inside Outlook's `winmail.dat` are read as the message's attachments, each by its
  own name, instead of being cited as one unreadable file.

## [0.1.74] - 2026-11-17

### Added

- **The library**: `GraphMe(workspace="name")` opens one of the app's workspaces, made when
  missing; `graphme.langchain.GraphMeLoader` (`[langchain]`) gives one LangChain `Document` per
  passage; a search model run on this machine is fetched the first time `embed`, `search` or
  `ask` needs it, and by `graphme setup`. `docs/library.md` and two notebooks on the invented
  samples show the API.
- A mail account says how many fetched mails wait for its workspace to be opened.

### Fixed

- A mail sign-in whose callback is opened twice says connected instead of failed.
- Files and folders Windows marks hidden or system (`$RECYCLE.BIN`, `desktop.ini`) are not
  listed, counted or read in a drive.

## [0.1.73] - 2026-11-16

### Added

- **On PyPI**: `pip install graph-me-maybe` installs the CLI and the Python API; `[server]` adds
  `graphme serve`, `[app]` the app (window, tray, MCP). The viewer that draws Office and Hangul
  files, a Chromium (without Chrome) and the web app are fetched from this version's release
  the first time they are needed, each checked against its `SHA256SUMS`; `graphme setup
  [--server]` (`graphme.setup()`) fetches them, and Neo4j, ahead of time. The installers
  install `[app]`, so the app is as before.
- A page whose original file was moved or deleted says so instead of showing a broken picture.

### Changed

- A question's embedding and split are made once and kept; pictures across workspaces come in
  the order of their rank.
- A document the question names must be written in the question: a file name the model copied
  from elsewhere no longer puts that document first.
- Reading: a PDF paragraph no longer takes in the cells of a table beside it; a worksheet owns
  its pictures once; a page with more units than can be read is said unread rather than left
  flat; wrapped Word pictures, text boxes in cells, list numbering 0, repeated slide shape ids.

### Fixed

- A Neo4j answering on the port that is not this home's is refused, and never sent this home's
  password.
- Races in the server around builds, deletes and workspace switches; the newest build is the
  one shown; Box listing stops polling; drive usage refreshes.
- A long row of page tabs no longer widens a narrow window.

## [0.1.72] - 2026-11-15

### Added

- **One question over several workspaces**: `/v1/search` and `/v1/ask` take `workspaces` (ids),
  and so does the MCP `search`/`ask`. Each workspace is searched in its own graph and the
  rankings are fused by reciprocal rank; each source says which workspace it came from.

### Changed

- Every workspace is now a graph of its own inside the one Neo4j the app runs (Neo4j
  Community holds one database), its nodes, passages and indexes named by the workspace and
  every statement held to them. A workspace whose graph was in its own folder is copied in
  once at the first start, counted and checked; a copy that fails leaves it where it was, and
  `GET /v1/workspaces` lists it under `unmoved` with the reason.
- A short document number written alone ("per QP-210") links to the document filed under it
  (its file name starts with it), whatever its digits; "SHA-256" still links to nothing unless
  a document is filed under it.

## [0.1.71] - 2026-11-14

### Added

- **Outlook by a Microsoft sign-in**: a personal account (Outlook.com, Hotmail) or a work or
  school one (Microsoft 365), read only through Microsoft Graph into a workspace of its own like
  any mailbox. Junk Email, Deleted Items and drafts are not read.
- A calendar invite in a mail is read as text: what, when, where, who.
- **HWP and HWPX** (Hangul) documents are read: drawn by rhwp in the browser and printed to the
  PDF they are read as, so their pages, outline, tables and previews are a PDF's. The viewer
  bundle carries the renderer (`hwp/`); an install without it says so. The file's own
  paragraphs are checked against the print, and any the renderer left out (an empty table
  cell, a wide table cut at the page edge) are set on pages after it, so their words are read.
- As a library: `graphme.read(path, provider=..., api_key=...)` and `GraphMe(...)` take their
  settings in code, the package carries `py.typed`, and `import graphme` loads no server, window
  or MCP package. `graphme.passages(document)` cuts a document read alone into the passages the
  space would make, each with its file, format, headings, sheet and cells, slide or pages.
- `tools/golden/evaluate.py <server>` scores a build of the invented samples against their
  expected graph, each measure on its own: mapping, split, relations, links, evidence, citation
  and the answer.

### Fixed

- Outlook for Windows' quoted message (its From:/Sent: header) is recognised in an HTML mail.
- "Disconnect, keep workspace" keeps the mail, so a kept message still opens.
- Reading a mailbox with no mail yet ends done instead of failing.
- `npm run api` runs on Windows.

## [0.1.70] - 2026-11-14

### Added

- **Mail as a source.** Manage › Mail connects a mailbox over IMAP (NAVER WORKS, Naver, Daum,
  Zoho, Gmail, or your company's server, with an app password), counts it and asks before
  reading anything: all of it, or only the last months. Mail is read newest first into a
  workspace of its own, new mail as it arrives while the app runs, and a message deleted from
  the mailbox leaves the graph. A message is read as text -- headers, body, the quoted history
  dropped once the message it quotes is in -- and its attachments are read once and cited with
  the mail that carried them. A mail workspace follows its mailbox alone: nothing in it is
  deleted or emptied from the app.
- **Gmail by a Google sign-in**, read only, where the build carries the project's Google client
  (`GRAPHME_GOOGLE_CLIENT_ID`/`_SECRET`); without one, Gmail connects over IMAP as before.
- **Dropbox, iCloud Drive and Synology Drive**, read from the folders their desktop apps sync,
  as Google Drive, OneDrive and Box are.

### Changed

- Every drive is under one **Drives** entry of the Manage menu, a tab each.
- A found message shows its subject, and its preview is the message -- headers, body,
  attachments -- not pages.

### Fixed

- Windows: the graph DB, Java and the search model are downloaded against the system's own
  certificates; a fresh PC refused github.com's and the graph DB never started.
- A graph whose graph DB ended under the app is started again on the next request instead of
  failing until the app restarts, and a graph DB that has ended is never stopped by its process
  number, which Windows may have handed to another process.
- A mail laid out with tables (most notification and newsletter mail) is read as its paragraphs,
  not one line; text it hides from its reader is not read; a line break in its HTML source is a
  space, as a browser shows it.

## [0.1.69] - 2026-11-05

### Added

- A document's page has **Open original**: the file it was read from opens in the app this
  computer opens it with (Excel, Word, a PDF viewer). Only files in a cloud drive had a link.

### Fixed

- Changes made outside the window -- MCP switched from the icon's menu, a workspace opened by an
  MCP client -- show in it within seconds: the MCP switch stayed on, and the top bar named the
  old workspace and counted its documents.
- "Quit completely" takes the icon out of the notification area; Windows kept it there until a
  pointer passed over it.
- The Windows installer ends an app from before 0.1.57, which writes no `server.json`, instead
  of stopping at "Graph-Me-Maybe is running".

## [0.1.68] - 2026-11-05

### Changed

- Each page of a long PDF or Word document is read knowing every heading before it. The
  headings shown to a page were cut to a budget, deepest first, so a late page could read its
  own subsection without the ones beside it.

### Fixed

- A file dropped on the app from another app or a page, rather than from a folder on the disk,
  is uploaded; it was passed over as nothing readable.

## [0.1.67] - 2026-11-05

### Changed

- A part of a figure (one panel of a chart, one piece of a diagram) no longer keeps its own
  picture beside the figure's, which already holds it; the app's folder keeps one picture per
  figure. Picking a part in the app shows the figure it belongs to.

### Fixed

- Two graphs whose Neo4j starts at the same moment no longer take the same port: the one that
  finds another graph answering there moves to the next free port.

## [0.1.66] - 2026-11-05

### Changed

- Turning the pages of a document in the preview is faster: once a page is drawn, the five
  pages before and after it are drawn behind it in one go, so they open without drawing.

### Fixed

- A question naming a code (letters and digits) that no document holds -- often a page number,
  or a code shown only inside a picture -- is searched for the rest of what it asks instead of
  finding nothing.
- An attachment is named in answers and in what an MCP client gets as you know it
  (`Memo.pdf`), without the tag that tells two attachments apart.

## [0.1.65] - 2026-11-04

### Changed

- Pictures cut from pages (tables, charts, photographs, scans) are kept as WebP: lossy for
  photographs, lossless for text and rules, so tables stay exact. The app's folder grows much
  more slowly; on the public benchmarks the stored index went from 3.3 to 1.2 times the
  documents' size (MMLongBench-Doc) and from 8.1 to 6.3 times (DocBench). Pictures kept before
  are still read.
- A graph's pictures are always kept beside it, wherever a command is run from.

### Fixed

- A PDF page laid out inside a frame -- a band down its side, a box around its text, ruled
  columns of running text -- is read as text again, not as one table holding the whole page.
  Real tables inside it are found as before. A table covering more than half of a page is
  checked with the page-reading model before it is kept.

On the public benchmarks, measured on this version: MMLongBench-Doc 71.2%, DocBench 85.9%.

## [0.1.64] - 2026-11-02

### Changed

- A chart or diagram drawn in a PDF's own lines and words, not pasted in as a picture, is
  described like any picture: its values and labels are written out, so a question about what it
  shows finds it, not only one about its title. The outline is shown the figure too. On the public
  benchmarks, measured on 0.1.59: MMLongBench-Doc 72.0%, DocBench 85.0%.

## [0.1.63] - 2026-11-02

### Fixed

- A workbook with a chart by date (days along the axis) is read; the whole file was refused as
  unreadable.

## [0.1.62] - 2026-11-02

### Added

- With **Allow changes** switched on (Manage › Keys and model, off by default), an MCP client can
  delete a document or a workspace, empty a workspace's graph, and read and change settings other
  than keys. A deletion or reset is asked first with a confirm code the client has to bring back
  after you agree. Keys, secrets and Aura uploads stay in the app.

## [0.1.61] - 2026-11-02

### Added

- An MCP client can open a document's original on your computer, in the app that opens it
  (Word, Excel, PowerPoint, a PDF reader): ask it to open the file it found. A file kept only in a
  cloud drive is fetched first.

## [0.1.60] - 2026-11-02

### Changed

- An MCP client searches Graph-Me-Maybe for any question your documents could answer, without
  being told to use it.

### Fixed

- Page numbers through MCP match the app's: a slide deck's first slide was read as page 2, and
  asking for page 1 found nothing.

## [0.1.59] - 2026-11-02

### Fixed

- Closing the window the first time no longer freezes it: the notice that the app keeps running
  is shown once the window is gone.
- Opening the app again from the Dock or the Applications folder after closing its window opens
  a window; it only woke the app running in the background.
- Open the app in the icon's menu brings the open window to the front.
- The background app writes its log to `app.log` in the app's folder.

## [0.1.58] - 2026-11-02

### Changed

- The menu bar icon on macOS is the app's mark in the menu bar's own colour, light or dark,
  instead of the coloured square shrunk.
- Switching a workspace on for MCP shows the notice about the client's model the first time
  only.

### Fixed

- An MCP refusal names where MCP is switched on: Manage › Keys and model, or the icon's menu.

## [0.1.57] - 2026-11-02

### Added

- An MCP server: `claude mcp add graph-me-maybe -- graphme mcp` lets Claude Code (or Claude
  Desktop, Cursor) search the documents, read an outline and a part of it, see a page, ask, and
  add a folder. A workspace is read only once switched on for MCP in Manage › Keys and model,
  after a notice that what a client takes goes to its model; one switch turns MCP off for all.
  A workspace other than the one open is read beside it, on its own Neo4j, for five minutes.
- The app keeps running when its window is closed, behind an icon in the menu bar (macOS) or
  the notification area (Windows): open the app, MCP on or off, start at login (off until
  chosen), quit completely. Closing the window the first time says so once.

### Changed

- The installers quit the running app -- its window, then the background app with its Neo4j --
  before installing, instead of asking for it to be closed first.

## [0.1.56] - 2026-11-02

### Fixed

- Switching workspaces right after opening one waits out the embedding the open workspace
  started (a second or two) instead of being refused as though a build ran.

### Added

- On Windows the Start menu shortcut and the window on the taskbar wear the app's icon, the same
  mark as graphme.io; both showed the generic icon of the executable uv writes.

## [0.1.55] - 2026-11-02

### Fixed

- On Windows the window no longer stops answering as it opens (0.1.54): the window handed to
  the page's title bar was walked into by pywebview, without end, off the window's thread.
- On Windows the window has no frame left beside the page, as in Claude's window: Windows 10
  drew a white line on the left, right and bottom of the active window, and every maximize and
  restore made the window taller by a title bar. It resizes from thin grips over its sides,
  bottom and bottom corners.

## [0.1.54] - 2026-11-02

### Fixed

- The window opens with Windows' own title bar when the header cannot take its place, instead
  of not opening (0.1.53's tests on Windows, with a stand-in webview, did not open it).

## [0.1.53] - 2026-11-02

### Changed

- On Windows the app's header is the window's title bar, as in Claude's or VS Code's window:
  Windows painted its own title bar light over the dark app whenever Windows was set to light.
  Dragging the header moves the window (with snapping, and a double click maximizes), and the
  header draws minimize, maximize and close. The window still resizes from its sides and bottom.
  It needs a WebView2 runtime that supports non-client regions; on an older one the window keeps
  its title bar. `GRAPHME_NATIVE_TITLE_BAR=1` keeps it always.

## [0.1.52] - 2026-11-02

### Added

- The macOS shortcut (`~/Applications/Graph-Me-Maybe.app`) wears the app's icon, the same mark
  as graphme.io; it showed macOS's blank one.

## [0.1.51] - 2026-11-02

### Fixed

- Saving a key or the model in Keys and model no longer breaks workspaces. The settings a save
  loaded named no home, so the app forgot its own Neo4j: the next workspace opened looked for a
  Neo4j at the default address and failed, and the app could not leave the workspace it was on
  until it was started again.
- When a passage's file was changed reaches the answer as a date. The graph keeps it as seconds
  since 1970, and the answer was handed the first ten digits of that number.
- On a phone, the answer's title keeps its line: squeezed by the note beside it, it broke a
  letter a line in Korean.

## [0.1.50] - 2026-11-01

### Added

- A question naming documents is answered from those documents alone, as much of them as the
  answer's budget takes. The other documents its search found stay on the page.
- An answer reads on into the documents its search found: past each document's share, the
  budget left goes to their next passages, best first. A long report holding the answer in more
  sections than its share was read from its first five passages and called silent on the rest.
- A found passage reaches the answer with what its document is: the file, how the document
  opens (where a byline, a source or a date stands), the pages the passage is on, and when the
  file was changed. A passage past the first carried only the file and its headings, so a
  question naming an article's source or a page was answered "not in the context".
- A question is searched in the documents' languages too. The question split is shown a line
  of each language the space is written in, and writes each query again in the ones the
  question is not in, names and codes kept. An English question over Korean documents found
  them only through the vectors, and often below the relevance floor.

### Changed

- Indexing is faster: a long document no longer keeps the share of model calls it was given
  when it started. Each document may take every call in flight, and the calls in flight
  (24) are shared by all the documents being read, so a long report read last no longer
  goes four calls at a time while the rest stand idle. A document's paragraph grouping
  sends all its asks at once instead of one after another. On DocBench (30 documents, 1,864
  pages) indexing went from 232 to 106 minutes, on MMLongBench-Doc from 36 to 28, at the same
  cost and accuracy.

### Fixed

- An answer is shown a figure once: a part of a grouped figure goes as the figure's crop, which
  holds it, instead of its own crop again beside the figure's. Each part had taken a place of the
  pictures an answer is shown, and a brochure's few figures filled them.
- A paragraph read off a scan goes to grouping whole: it was split back into its lines and
  the same paragraph decided again. Grouping still joins it across a column or a page.
- A caption longer than its field is cut to fit, and a grouping answer that carries on two
  units the window before settled apart loses that group alone. Either one refused the
  whole call before: a page's captions, or a window of paragraphs, were asked again and
  lost.
- A table's caption, and that of a scanned chart or picture with a printed title, is
  searched with it. A passage took a visual's own text first and its caption only when it
  had none, so what a table's values come to, or a scanned chart's values, never reached
  search. Passages are cut again on the next embed.
- A flowing document's chapters stay where its headings put them. Each page break asked
  again where a page's first heading went, and a chapter often went under the one before it,
  carrying every later chapter down a level. Only what is not a heading is joined at a page
  break now, which also asks fewer of them. A document whose title is a picture no longer has its
  appendices hung under its first chapter.
- A page's outline is read inside the page only, as the build keeps it. The page was asked
  to hang its units under sections of earlier pages, which the build then threw away for the
  page joins to decide, and two readings of one page split on exactly that. The earlier
  outline goes as indented lines to recognise headings by, the rules say what reads under
  what, and the rule flags repeated in the request are gone.
- A scanned PDF page stored on its side and turned for display is read where it is shown:
  what was read lay elsewhere on the page, and a turned page was judged against the wrong
  area.
- A table or a chart read off a scan is shown to the answer by its own crop, not the whole
  scanned page scaled down; the scan goes only for the words read off it.
- A page the provider will not read (a content filter) is asked once, not three times.
- A question split longer than asked for is cut to fit rather than thrown away, and the split
  goes on when the languages of the space cannot be read.
- Finding borderless worksheet tables, and binding a page's crops, no longer grow with the
  square of a sheet's rows or cells; a scanned page is judged and drawn faster, at the size
  the model reads.
- A DOCX table the layout breaks over a page is cropped from every page it is drawn on, its
  pieces joined top to bottom, so its caption and the answers that use it see every row.
  Before, it was cropped only on the page showing most of it.
- A PDF table the page end breaks off is one table: when the first piece is the last thing
  on its page and the second the first on the next -- only a running header or a page number
  between them -- and both are drawn on the same columns, the second is held by the first
  and the two are cropped as one picture.
- A PDF table with a band of words across it and no rule around the band -- "Plant 2" over
  the rows that follow -- is one table, the band one of its rows. Before, it was two tables
  with the band a line of text between them, read as a heading over the second half. The
  halves have to be drawn on the same columns with only that line, a row high, between them.
- A table, a picture or a chart on a scanned PDF page is read as one: the page-reading
  model says what each piece of the scan is, and a table becomes a table with its rows, a
  picture or a chart a picture or a chart -- each cropped from the scan and captioned like
  the file's own. Before, a scanned table was a line of text per row and a scanned chart
  was nothing.
- A worksheet table with no border is a table: a row of headings over two rows or more
  that fill those columns, with a column holding one kind of value (numbers, dates). Before,
  a borderless table under a hundred rows became loose cells, every value hung flat under
  the first heading. Rows of words under headings, or headings over one row, stay as cells.
- A PDF line set in with spaces is read as set in. The spaces were trimmed and, being glyphs
  themselves, left the line starting where its heading does, so a nested item came out level
  with it.

## [0.1.49] - 2026-10-29

### Added

- Scanned PDF pages are read. A page that is a picture of a page -- its only content one
  picture, or pictures covering most of it with at most a stamped line or three of the file's
  own words over them (a filing header, a page number) -- goes to the page-reading model,
  which copies its text with where each piece sits; words the file already holds are not
  read twice. The text
  is searched and outlined like the file's own, marked as read by the model, and an answer
  that uses it is shown the scan it was read from. A page with nothing to read, or nothing
  but words the model could not make out, stays a picture. Each scanned page is noted in the
  document's warnings.
- A scanned or photographed page pasted into a DOCX, PPTX or XLSX -- a letter, a form, a fax
  -- has its text copied in full into its caption, in reading order, instead of a summary of
  what it is about.

### Fixed

- A picture filling a page or slide with nothing printed over it -- a scan pasted onto a
  slide -- is what the page says: it is cropped and captioned. Before, it was taken for the
  backdrop and left out of search.

## [0.1.48] - 2026-10-29

### Fixed

- A question that names a document -- by its number, its file name or its title, however
  briefly -- has that document first when the search found it. Before, a question such as
  "QA-2025-0101 document summary" put other documents first that mentioned the number beside
  the question's common words.

## [0.1.47] - 2026-10-29

### Changed

- A question asks for documents, not passages: the number chosen beside the question box (and
  `documents` in `/v1/search`, `/v1/ask`, `GraphMe.search`/`ask`, `graphme ask --documents`,
  `GRAPHME_RETRIEVAL_DOCUMENTS`, default 5) is how many documents are found. The passages are
  walked best first until that many documents are reached, at most five a document, so one
  document can no longer crowd the others out, nor is a document's sixth best passage dropped
  for a weak one elsewhere. The page shows every document found; the answer reads the best of
  them, linked documents included, up to 12,000 tokens. `top_k` and `GRAPHME_RETRIEVAL_TOP_K`
  are still read, as the number of documents.
- The documents linked to a found document are looked up once for that document, not once for
  each of its passages.
- A linked document is brought along only with passages that reach the same relevance floor as a
  passage found; one with none is left out, and so is what it links to. A link says two
  documents belong together, not that the other answers the question.
- The found documents read more easily in a narrow window: each name has the first line to itself
  (its labels below it), every row carries the hop badge the legend above uses, and the lines that
  show what is linked under what are stronger.

### Fixed

- A citation in the answer takes the preview back to the cited passage's page even when that
  document is already open and the reader has moved to another page or passage.

## [0.1.46] - 2026-10-29

### Fixed

- A picture inside an EMF or WMF whose bitmap names its colour layout by masks (`BI_BITFIELDS`:
  RGB565 from a 16-bit screen, or 32 bits in another byte order) is drawn instead of being left
  out while the metafile's lines and text still draw.
- A worksheet picture placed by a start cell and a size (`oneCellAnchor`) with no position of
  its own, as openpyxl and some other tools write it, is drawn instead of left out.
- A build from a folder no longer fails at random with "the graph could not be built": a
  document was counted as let in a moment before its reading existed, and looking it up then
  failed the whole build.

## [0.1.45] - 2026-10-29

### Fixed

- A smoothed line chart in a Word or PowerPoint file is drawn with its axis covering the curve,
  as Excel draws it: a line leaving a run of zeros dipped below an axis that stopped at zero.
  Workbooks had this already.
- A combo chart in a Word or PowerPoint file with its columns on the secondary axis is drawn
  instead of `Unsupported chart`. Workbooks had this already.

## [0.1.44] - 2026-10-28

### Fixed

- A Neo4j the app or a command started is stopped when what started it is killed or crashes,
  instead of running on with nobody to stop it (a small watcher process stops it). Test runs cut
  short left them running, twenty at once.
- The app's Neo4j takes SIGTERM: the app blocks its ending signals in every thread but the one
  waiting for them, and its Neo4j inherited them blocked, stopping only when killed after a minute.

### Changed

- The roadmap, README, CLAUDE.md and the install guide brought up to date: what is done, what is
  open now, and where pages looked at and crops are kept.

## [0.1.43] - 2026-10-28

### Added

- Pages looked at are kept on disk (500 MB by default, `GRAPHME_PREVIEW_CACHE_MB` in Keys and
  model's advanced settings; the oldest go first), so looking at a page again needs no file -- a
  cloud drive's file is no longer downloaded again to show it, even after a restart. A document
  deleted, or the graph reset, takes its pages kept.
- A cloud drive's file downloaded to draw a page is given back to the cloud once it has not been
  looked at for five minutes, and the files put in a download are given back once zipped -- only
  those that were online only before.
- Each drive's page says how much of it is kept on this computer (bytes and files), measured in
  a second or two without asking the cloud for folders never opened.

### Changed

- A build gives back to the cloud what it read: a Box Drive, Google Drive or OneDrive file kept
  online only before the build is made online-only again as soon as it is read, so building from
  a large folder no longer leaves every file on this computer. Files you keep downloaded yourself
  are left as they are. A file macOS's Spotlight downloads again to index it is given back again
  (during the build, and 30 seconds, 2 and 10 minutes after it).
- A build lets documents in a few at a time -- as many as it reads at once (16) and as many again
  waiting -- instead of reading the whole folder first to see what is in the graph already and
  what each file carries: a cloud folder fetched ahead filled the disk faster than it was read.
  The total grows as files carried inside documents are found.

## [0.1.42] - 2026-10-28

### Fixed

- Crops and pictures no document uses any more are deleted: after a build, after deleting a
  document or resetting the graph, and when the app starts. They were never deleted before, and a
  graph read again and again kept every old one -- on one machine 98% of the folder (over 700 MB).
- Documents a build puts in the graph are no longer held in memory as read until the app quits;
  they are held as the graph keeps them, as after a restart.
- Each workspace keeps its crops beside its graph, so deleting it takes them too.

## [0.1.41] - 2026-10-26

### Changed

- The README, the install and user guides, retrieval and `.env.example` say what the app does now:
  search runs on this machine with no key unless a cloud embedder is chosen, the cloud drives
  (Box Drive, Google Drive, OneDrive/SharePoint), workspaces, the last build's result, and the
  search model's files in the app's folder.

## [0.1.40] - 2026-10-26

### Added

- OneDrive/SharePoint: Manage › OneDrive/SharePoint reads your OneDrive and the SharePoint
  libraries synced to this computer by OneDrive's desktop app, browsed and built from like the
  other drives. Without OneDrive, the page links to its download page.

## [0.1.39] - 2026-10-26

### Changed

- Box and Google Drive pages say plainly that a drive is connected to pick from. Without the
  drive's desktop app, the page links to its download page and checks again once it is installed.

## [0.1.38] - 2026-10-26

### Added

- Workspaces: graphs kept apart, each with its own documents, passages and links. The one open is
  named in the top bar; its menu opens another, makes one or renames it. Opening another takes a
  few seconds; the one left stops behind. Danger zone deletes a workspace once its name is typed.

### Changed

- Box Drive and Google Drive folders fill the page, the name column taking the room.

### Fixed

- A highlighted passage on a page is a highlighter's yellow in the dark theme too, not brown.

## [0.1.37] - 2026-10-26

### Added

- Google Drive is read through Google Drive for desktop, as Box Drive is: Manage › Google Drive
  finds the folder it keeps on this computer, asks once whether to connect, and is browsed as a
  file browser. No Google Cloud project, OAuth client or company approval is needed.
- The last build's result stays in the Manage side menu: how many went in, were already in and
  failed, and **Show result** lists each failed document with why, beside its name.
- An Office file locked by a password or rights protection says so, instead of "may be damaged".

### Changed

- Why a document failed is said in the chosen language.
- Every picture sent to a model is held to 1568 pixels on its long edge and about 1.15 million
  pixels, what a model reads whole; a huge picture inside an Office file is scaled down in a
  copy before its pages are drawn, so the viewer no longer refuses it.

### Fixed

- A workbook whose chart plots a single cell, rather than a range, is read; it failed as
  "could not be read".

### Removed

- Google Drive's sign-in with your own OAuth client and Google's picker, with its two settings
  (`GRAPHME_GOOGLE_CLIENT_ID`, `GRAPHME_GOOGLE_CLIENT_SECRET`).

## [0.1.36] - 2026-10-26

### Changed

- Box Drive is read only once you connect it: Manage › Box shows the folder it found and asks.
  The answer is kept, so it connects every time the app opens until you disconnect it.
- Box and Box Drive folders are shown as a file browser shows them: a Back row always first,
  Select all under it, then every folder and file with its date and size. Double-click (or
  Enter) opens a folder; the checkbox picks it. Files of formats not read here are shown greyed
  and cannot be picked.

## [0.1.35] - 2026-10-26

### Fixed

- Building from a large Box Drive (or other cloud-drive) folder no longer stops at the first
  folder that times out listing. Box answers "too many requests" while thousands of folders are
  listed: a folder that times out is asked again after 10 and 30 seconds, then once more after
  the rest is listed; folders are then listed more slowly. One that still does not list is
  passed over and shown among what was not read, and the rest is built.
- While a build looks through folders it says how many documents it has found so far.

## [0.1.34] - 2026-10-26

### Added

- Select all: a row above each Box and Box Drive folder listing checks or clears everything in
  the folder shown.

### Fixed

- A build embeds its passages with the search model run on this computer. Since 0.1.32 a build
  skipped embedding when no embedding key was set, so newly built documents were not found by
  questions. The next build embeds those too.

## [0.1.33] - 2026-10-26

### Added

- Box: sign in read-only with your own Box app, browse your folders in Manage › Box, check
  folders and files, and build the graph from them. Files stay in Box; a version read before is
  not fetched again.
- Box Drive: when Box's desktop client is on this computer, Manage › Box finds its folder and
  lets you check folders and files there and build from them -- no Box app and no approval from
  your company needed.

### Fixed

- Building from a folder answers at once and looks through the folder behind, saying so: Box
  Drive lists a large folder by asking Box, and the button seemed to do nothing for minutes.

## [0.1.32] - 2026-10-25

### Added

- Search runs on this machine by default: no key, and no document leaves it. Keys and model
  offers two search models -- General (harrier-oss-v1-0.6b, many languages) and Korean
  (KURE-v1) -- each saying whether it is installed, with Install and Remove. The chosen one is
  installed on its own the first time the app starts, and the graph is embedded again whenever
  another is chosen. OpenAI and Gemini embeddings stay available in Advanced settings.
- The default model is GPT-6 Luna (OpenAI): compared with other low-cost vision models on the
  same pages, it read them as closely to Claude Haiku as any, at about the same price.
- Keys and model keeps the keys first; who answers, its address and model are under Advanced
  settings.

## [0.1.31] - 2026-10-24

### Fixed

- A PDF with many tables is prepared several times faster: a table's text is read once
  rather than once for each cell. Documents waiting to be read beside one being read no
  longer sit in "drawing pages" for minutes. A letter drawn across a cell's rule now goes to
  the cell holding most of it.

## [0.1.30] - 2026-10-24

### Added

- A build and a document's reading say how long they have taken: beside the progress while
  they run, and in the build-done message and on the document page once they end.

### Fixed

- The percent shown no longer steps back when a stage replaces its estimate with a larger
  count of its own; it holds until the reading passes it.

## [0.1.29] - 2026-10-24

### Added

- A document being read says how far it is, in percent, with the stage under way (figures,
  paragraphs, outline, captions, references) and its count -- every question the reading will
  ask the model is counted before it is asked. A build's status says its percent over all its
  documents while they are read.

## [0.1.28] - 2026-10-24

### Fixed

- The app ignored a request to end it from the system (SIGTERM) since 0.1.27; it ends again,
  and stops its graph DB as it does.

## [0.1.27] - 2026-10-24

### Fixed

- Quitting the app from the Dock or with Cmd+Q, or the system ending it, stops its graph DB
  (Neo4j) too; it went on running with no app.
- Page furniture -- running headers, page numbers, a mark printed on every page -- is dropped
  from the outline instead of kept at the top of the document.
- A picture dropped as decoration takes the words printed on it: a stamp on a header icon no
  longer stands at the top of the document on every page. A mark printed where a content
  picture reaches the page's corner is still kept with that picture.

## [0.1.26] - 2026-10-24

### Changed

- The "not ready" warning says the LLM API key or the search API key is missing, with the
  provider chosen, instead of naming OpenAI's variable whatever provider answers.

## [0.1.25] - 2026-10-24

### Changed

- Keys and model asks who answers and who searches first, then the keys, each marked for
  answers or for search: an OpenAI key at the top no longer reads as required when another
  provider answers.

## [0.1.24] - 2026-10-24

### Changed

- Keys and model: the chat and embedding providers are chosen from a list, and choosing one
  shows its key field at once, saved together. A Claude (Anthropic) key can be put in directly.
- With Anthropic, the default model is Claude Haiku, the model the outline reading was tuned on.

### Fixed

- Saving a new provider together with its key no longer refuses the key.

## [0.1.23] - 2026-10-24

### Changed

- A call waiting to ask the model again after it was turned away (an overloaded endpoint) no
  longer keeps its slot: other documents' calls go on meanwhile.
- A document read beside many others asks a few of its pages at a time instead of two dozen,
  so a large build no longer keeps hundreds of idle threads.

## [0.1.22] - 2026-10-24

### Added

- Google Drive as a source: connect with your own OAuth client, pick files (or folders) in
  Google's picker, and build them into the graph. Files stay in Drive -- the app fetches one only
  while it reads, draws or downloads it -- and only changed files are read again. The app reads
  only the files picked (`drive.file`); the sign-in is kept in the OS credential store.
- A chart in a Word file is part of the graph, as a deck's chart is: its title, what it plots,
  a crop and a caption.

### Changed

- A PDF or Word document's outline is read page by page side by side, then every page break
  is joined on its own: where each page's top lines go under, or beside, what the page before
  left open. A long document no longer waits for one page at a time, and one page read wrong
  no longer carries into every page after it.
- The app's own graph DB (Neo4j) asks for a password. The app makes it the first time and keeps
  it in `neo4j-data/password`, readable by your user alone; a graph from an earlier version is
  given one the next time it starts. Before, any page open in a browser on the same computer
  could reach the graph.
- Documents are put into the graph as each finishes reading, and one already put in no longer
  shows as queued while the rest are read.

### Fixed

- A formula reading a sheet whose name is written in Korean (or any non-Latin script) links to
  the table it reads.
- Words in a PDF table's cells keep their spaces; a heading printed above a table is not taken
  inside it; a coloured band across a cover no longer swallows the title printed on it, while a
  picture the width of the page in the body keeps what is written on it.
- Word paragraphs that the page shows as one are joined.

## [0.1.21] - 2026-10-20

### Changed

- No page image is kept for every document. The build writes where each node is drawn on the
  graph, a preview shows a document by that, and only the page looked at is drawn, when it is
  looked at, at a lower resolution. Opening a large workbook no longer reads, binds and draws
  all of it again. Page images and graphs kept by earlier versions are cleared at start.
- A document built before this version is drawn and bound again when opened, as before; build it
  again to open it the new way.

## [0.1.20] - 2026-10-20

### Fixed

- A document uploaded or carried in another one opens from its kept pages after a restart,
  instead of being drawn again into a second folder.
- A page drawing that fails is said as such ("the pages could not be drawn"), not as a file that
  may be damaged.
- A text box drawn inside an Excel chart is read as text the chart holds, like one laid over it.

## [0.1.19] - 2026-10-20

### Fixed

- The app answers from the moment it starts: the startup check of the model and embedding
  servers runs behind it instead of before it. The installers compile the app's Python once at
  install, so the first start after an update does not.
- Text boxes on a worksheet are read: one over a chart or a picture goes under it, and its words
  are found by search. Only a box over a picture was kept before, inside the picture's metadata;
  one over a chart or on its own was lost.
- Two drawings that only graze at a corner -- a chart beside a table and a photo below it -- stay
  two pictures. Merged, their rectangle took the table and the headings between them, and the
  sheet's outline put every section under the table.
- A `.dump` export works on Windows. Its scratch Neo4j is stopped by force there, and the dump
  refused the database it left ("Active logical log detected"); the scratch Neo4j now checkpoints
  every write before it is stopped. CI makes a `.dump` on Windows and macOS.
- A file edited and built again replaces what was read from it before: the old reading no longer
  stays beside the new one, where answers wavered between the two values. With the app running,
  an edited file is read again instead of counting as known.
- A file moved to another folder is found where it is now, for its pages and its download.
- A document drawn once opens from its kept pages after a restart without its file: a moved or
  deleted original no longer stops its pages from opening, and opening it no longer reads the
  whole file to check them.
- A document number or code asked on its own (`QP-210`) finds the Korean sentences naming it with
  a particle run on (`QP-210의`), which the search's analyzer had kept as one word.

## [0.1.18] - 2026-10-19

### Changed

- Everything is in English by default: the app opens in English unless Korean is chosen in the
  settings menu (it used to follow the browser's language), server, CLI and installer messages are
  in English, and the sample documents are an English set of the same fictional company. An answer
  still follows the question's language.
- The README is rewritten for new users and contributors, with installation, the user guide and
  retrieval moved to `docs/installation.md`, `docs/user-guide.md` and `docs/retrieval.md`; all
  documentation is in English.
- The contributor kit: a new `CONTRIBUTING.md` with a map of the code, issue forms for bugs and
  feature requests, an English pull request template, `CODE_OF_CONDUCT.md` and `SECURITY.md`.
- A worksheet's outline is asked like a slide's or a page's: text a chart or picture holds goes
  out inside that visual, not again beside it, and pictures and charts are placed by the extent
  they are drawn at rather than the cells they are anchored to. Text and tables are still placed
  by their cells.
- Reading a workbook no longer draws a preview of every table and chart that nothing used, and
  matplotlib is no longer a dependency.
- `import.sh` and the app's own `.dump` build the `neo4j-admin import` command and the graph's
  constraints and indexes from one place, so a new index reaches the export too.
- Reopened documents are redrawn only when the code that draws, reads or binds them changes, or the
  browser does: a release changing only the server, the CLI or the wording no longer redraws every
  document once.

### Fixed

- A page whose model answer is not JSON at all is asked again, like one that misses a field,
  instead of being left unread on the first try.
- Manage › Library keeps asking while the graph DB starts, as the map does, instead of saying it
  cannot reach the graph DB until the page is opened again.
- When the graph DB fails to start, every page waiting for it is told; none starts it again inside
  its own request.
- A downloaded zip's folder and file names hold no control characters or marks that turn text
  around on screen.

## [0.1.17] - 2026-10-19

### Fixed

- On Windows without the Visual C++ runtime, the installer finished with only a warning that the graph DB could not be downloaded. The app then would not start, and the cause was not visible. The installer now loads the app once. If a runtime DLL (`vcruntime140.dll`, `vcruntime140_1.dll`, `msvcp140.dll`) is missing, it says so and installs the Visual C++ redistributable with winget (Windows asks for permission). If that fails, it prints the download address and ends the installation as failed. If the DLLs are present and the app still fails, it shows the error Python raised, unchanged.
- `missing-files.txt` listed only document IDs. For a document in the graph, it now lists the folder it was meant to go into, the file name and the path it was looked up at. For an ID that is not in the graph, it says so.

## [0.1.16] - 2026-10-19

### Changed

- When a document is opened after the app is restarted, DOCX, PPTX and XLSX files are no longer drawn again. The renderer stores the geometry it measured (`pages.json`) and the document graph after binding (`bound.json`) next to the page images. It uses them when the file content, the code and the viewer bundle are unchanged and every picture the graph points to is still stored. Reopening runs neither Chrome nor extraction.

## [0.1.15] - 2026-10-19

### Added

- Download the original files of the documents found by a question in one go. Use **Download** above the results to choose files one by one, by hop (1st, 2nd, 3rd), or with select all / clear all, and download them as one zip. Inside the zip, files are split into folders by hop, as on screen. Files with the same name are both included. Files that cannot be opened are listed in `missing-files.txt` (`GET /v1/documents/files.zip`).

## [0.1.14] - 2026-10-19

### Fixed

- On English Windows (console cp1252), the installer's graph DB download failed because of one Korean message line. The message is now written in English, and characters that cannot be printed are replaced.
- The Windows installer only warned when a download failed but still left a failing exit code (the Chromium download behaved the same way).

## [0.1.13] - 2026-10-19

### Changed

- **Docker is no longer used.** On Windows, Docker Desktop ran dozens of CLI plugins every 12 seconds while any container was running, which made the whole PC stall. The app now starts the graph DB (Neo4j Community 5.26) itself.
  - The installer downloads Neo4j and a Java runtime (Temurin 21, about 210MB together) from the official distribution sites, checks the checksums and places them in `neo4j/` and `jre/` in the app folder. If the download failed, the app downloads them when it first opens (`GRAPHME_NO_NEO4J=1` postpones this).
  - When the app opens, Neo4j starts as a child process without a window (no password, 127.0.0.1 only, the first free port from 7687). It stops when the app closes. The terminal `graphme` uses that Neo4j if the app is running. Otherwise it starts one and stops it when it finishes.
  - The graph lives in `neo4j-data/`, so it survives updates. A Neo4j that answers on that port is not used unless it uses the data of this app folder (for example, the WSL app on the same PC).
  - `.dump` and the Aura upload use the `neo4j-admin` that is downloaded with it, on a graph built separately in a temporary folder.
  - Removed: the Docker Desktop install offer, the automatic start and stop, and `GRAPHME_DOCKER_AUTOSTART`, `GRAPHME_NEO4J_ADMIN_IMAGE`, `GRAPHME_NO_DOCKER` and `GRAPHME_YES`.
  - Graphs that were in Docker up to 0.1.12 are not migrated. Read the documents again, and delete the leftover containers with `docker rm -f graphme-neo4j; docker volume rm graphme-neo4j-data graphme-neo4j-logs`.
- If `.env` has `GRAPHME_NEO4J_URI`, the app does not start Neo4j and uses that one (Neo4j Desktop, another server, Aura). `GRAPHME_HOME` in `.env` can change the app folder.
- Uninstall: a normal uninstall removes Neo4j and Java (`neo4j`, `jre`) and keeps the graph (`neo4j-data`). With `GRAPHME_PURGE=1`, the graph is removed too.

### Fixed

- The app window (`graphme-app <folder>`) did not pass the app folder it received as an argument to the server, so the server used the default app folder.

## [0.1.12] - 2026-10-19

### Fixed

- Docker Desktop that the app had started automatically stayed running after the app was closed. On Windows, Docker Desktop can run CLI plugins all at once every few seconds and make the whole PC freeze for moments. Now a Docker Desktop started by the app is stopped when the app window closes (Windows `docker desktop stop`, macOS `quit app "Docker"`). A Docker the user had already started is left alone.

## [0.1.11] - 2026-10-19

### Fixed

- The screen did not update itself.
  - While Docker and the graph DB were getting ready, the screen stopped asking again after three 503 responses and stayed on "Cannot connect". Now, while the server answers "preparing", the screen keeps asking every 3 seconds and shows progress instead of an error. It changes as soon as the server is ready. The error and "Try again" appear only on a real failure (Docker is off, or it is not ready after more than 3 minutes).
  - The document list and the links map are requested again each time you enter the tab and each time you return to the window. A graph changed by `graphme build-graph` in the terminal is also picked up.
- While the Neo4j container was starting after Docker came up, screen requests were blocked for more than 20 seconds. Opening the graph now happens in the background, and a screen request is answered within 2 seconds with "Preparing the graph DB".
- On Korean Windows, creating a `.dump` printed a `UnicodeDecodeError` because docker output was read as cp949. Output of programs the app runs is now read as UTF-8.
- `graphme export-corpus OUT --dump` created a file without an extension. It now adds `.dump`, and if a folder is given it creates `graph.dump` inside it.

## [0.1.10] - 2026-10-19

### Fixed

- The `.dump` export failed on Windows. `import.sh`, `schema.cypher` and `README.md` in the export bundle were saved with CRLF, and the container's `sh` rejected `set -e`. They are now written with LF on every OS.
- The export failure message repeated the same text. It now shows the first line of the error (the Aura password is masked).
- Documents read after the graph was cleared did not appear on the Ask screen or the links map. Clearing removed the build state from the cache, so the screen never saw the end of the next build.
- While the graph DB was opened for the first time (starting Docker, pulling the Neo4j image), screen requests were blocked for minutes. If it does not open within 2 seconds, the server answers "Preparing the graph DB" and the screen asks again by itself. Builds and exports still wait.

### Changed

- `graphme build-graph` now also creates the question embeddings after reading (same as the app). Use `--no-embed` to skip them.
- On macOS, no window is shown when Docker Desktop is started automatically (`open -g -j`).
- In the app window, F5 and Ctrl+R (Cmd+R on macOS) reload the page.
- The document names on the document links map are drawn in a larger font.

## [0.1.9] - 2026-10-18

### Fixed

- A Windows shortcut made before 0.1.5 pointed to `graphme-app.exe` with the `app` argument still attached, so the app folder became `…\Graph-Me-Maybe\app`. The result was the API docs instead of the screen, no keys, graph or viewer, and one level deeper each time it opened. The installer now clears the shortcut arguments, and `graphme-app` accepts only a full path as the app folder.
- Automatic start of Docker Desktop did not work on Windows. `docker desktop start` can report success with "already running" even when it is off, so the app now runs `Docker Desktop.exe` directly.
- Closing the app window could leave the process running because of leftover threads. The app now ends right away when the window closes.

## [0.1.8] - 2026-10-18

### Added

- If the graph is needed and Docker Desktop is off, the app starts it (Windows `docker desktop start`, or `Docker Desktop.exe` if that is missing; macOS `open -a Docker`). While it starts, the screen shows "Starting Docker" and asks again by itself (the server answers 503 with `Retry-After`). If it is still not ready after 3 minutes, the app tells you to check whether a prompt such as a terms agreement is open. Turn this off with `GRAPHME_DOCKER_AUTOSTART=0`.

### Fixed

- When Docker was off, `docker` was run again for every request. The "off" result is now remembered for 5 seconds, so the requests of one screen share one check.
- README: how to completely remove an app installed in WSL, including its keys and graph.

## [0.1.7] - 2026-10-18

### Fixed

- In the Windows app window, a black console window flashed each time Docker, page drawing or export ran. Every program the app runs is now run without a window (in one place, `graphme/processes.py`).

### Changed

- Running `install.sh` in WSL no longer installs. It points to the Windows installation (`install.ps1` in PowerShell). This prevents two copies of the app on one PC. To install in WSL anyway, use `GRAPHME_WSL=1`. Removing an already installed WSL app (`--uninstall`) works as before.

## [0.1.6] - 2026-10-18

### Added

- App window: Graph-Me-Maybe in the Start menu (Windows) and the Applications folder (macOS) now opens in an app window with no address bar, instead of a browser tab and a black console window (new command `graphme-app`, pywebview). The server runs behind the window and stops when the window is closed. If the app window cannot be shown, it opens in the browser. `graphme app` still opens in the browser.

### Fixed

- The terminal `graphme` command read only the `.env` in the current folder, so it could not use the installed app's keys and graph data. If the current folder has no `.env`, it now uses the one in the app folder.
- When a command cannot run (no key, Docker off, and so on), it now prints one line, `오류: …` (Error: …), instead of a long traceback. For a key error, it also says where to enter the key.
- The WSL app and the Windows app on one PC took each other for their own. `/health` now reports the app folder, and the app launcher and the installer count only an app in the same folder as "running". If Docker is off or the app's Neo4j container is off, and another Neo4j answers on that port, the app does not use it and says why.
- If `GRAPHME_NEO4J_PASSWORD` is set, the app does not start a Neo4j container (the user is deliberately using a Neo4j they started themselves).

## [0.1.5] - 2026-10-18

### Removed

- The old path that handled one document as a SQLite index, and its CLI commands `ingest`, `query`, `inspect`, `evaluate` and `export-neo4j`. Documents are now put into the graph space with `build-graph`, queried with `ask` and exported with `export-corpus`. The settings that only that path read, `GRAPHME_HIERARCHY_MODE`, `GRAPHME_UNIT_GROUPING`, `GRAPHME_NODE_BUDGET`, `GRAPHME_TOKEN_BUDGET` and `GRAPHME_MAX_HOPS`, are no longer read either.
- Unused code (a grounding path that nothing called, VLM page splitting, fields that were never read) and duplicate code were cleaned up.

### Fixed

- After installing with the installer, the CLI and Python API (such as `graphme build-graph`) could not find the viewer in the app folder, so they could not draw DOCX, PPTX or XLSX. All commands now use the installed viewer. If there is no viewer, they say so and explain how to build it.
- Excel: when the same cell on two sheets had formulas reading the same table, the second link was missing. The format of a JPEG picture is now written as `image/jpeg`, not `image/jpg`.
- The internal separator in attachment file names (`.emb…`) showed up in the evidence list of the Python API example and the HTTP example (`graphme.shown_name`).
- With colima's default port forwarding (ssh), the first Neo4j started could not be reached. The README and the error message now point to `--port-forwarder grpc`.

### Changed

- Excel and PDF extraction no longer read the same area or page several times (same result, faster).

## [0.1.4] - 2026-10-18

### Fixed

- The installer finds the latest release through the GitHub API. Right after a release, the `releases/latest` address pointed to the previous version for a while, so a version one lower was installed (that address is used only when the API limit is exhausted).
- Linux and WSL: Korean text on DOCX, PPTX and XLSX pages is drawn with the font bundled with the app (Pretendard). Even without a Korean font on the system, it does not break into boxes, and installing `fonts-noto-cjk` is no longer needed.
- If the app was restarted right after being stopped, it came up on 8766 instead of 8765. A connection that has just closed (TIME_WAIT) is no longer treated as the port being in use.

## [0.1.3] - 2026-10-18

### Fixed

- Linux and WSL: if there is no Korean font, the installer tells you to install `fonts-noto-cjk` (0.1.4 replaced this with the app's own font, so the message was dropped).
- README: updated for the Linux and WSL installation path, Node 24, the public repository address, and the installer also installing the web app.

## [0.1.2] - 2026-10-18

### Fixed

- WSL: `graphme app` opens the screen in the Windows default browser, not in Linux Chrome inside WSL (can be changed with `BROWSER`).

## [0.1.1] - 2026-10-18

### Fixed

- Korean text in table and chart previews was drawn as boxes (□). The Korean font Pretendard (SIL OFL) is now included in the package and used for drawing.
- Windows: text files are read and written as UTF-8, so rendering no longer hangs on documents that contain Korean. `xlsx-bundle` failed with "Access is denied" when it tried to change an open file; this is fixed too.

## [0.1.0] - 2026-10-18

### Added

- One-line installers for macOS and Windows (`install.sh`, `install.ps1`) and `graphme app`; pages
  drawn through Playwright for Python (no Node needed to run).
- Python API: `graphme.read` (read one document) and `GraphMe` (add, embed, search, ask, documents, delete, reset, export).
- Model providers: for chat, OpenAI, Anthropic and Gemini (`GRAPHME_PROVIDER`); for embeddings, OpenAI and Gemini
  (`GRAPHME_EMBEDDING_PROVIDER`). Only OpenAI has been checked with real calls.
- HTTP server: `graphme serve` — `/v1` (files, job polling and cancel, search, answer, export), `/health`, `/docs`,
  and locking with `GRAPHME_API_KEY`.
