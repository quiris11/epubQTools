epubQTools [![Release](https://img.shields.io/github/release/quiris11/epubqtools.svg)](https://github.com/quiris11/epubqtools/releases/latest)
==========

<p align="center">
  <a href="README.md"><img alt="English" src="https://img.shields.io/badge/English-0969da?style=for-the-badge"></a>
  <a href="README.pl.md"><img alt="Polski" src="https://img.shields.io/badge/Polski-lightgrey?style=for-the-badge"></a>
</p>

epubQTools fixes EPUB e-books so that they read well, especially on Kindle
readers (Send to Kindle).

## What it does
* fixes errors which spoil reading: broken styles, covers, links, empty titles,
  the table of contents, spaces in the names of files inside the book (changes
  them to `_`, because some readers do not open such files)
* makes notes open in a pop-up window on Kindle
* hyphenates words in the language of the book (see below)
* adds approximate page numbers to books which have none
* in Polish books does not leave single letters (e.g. "w", "i", "z") at the end
  of a line - they go with the next word; in letter-spaced text (e.g.
  "t o   j e s t") the words do not run together
* removes texts and pages added by some shops (hidden texts, fundraising and
  support pages, runs of invisible characters which older Kindles show as
  boxes)
* makes embedded fonts readable for readers (decrypts obfuscated fonts)

The original book is not changed: the fixed book is a new file (in calibre a new
version of the book, with the original kept).

You can use it in two ways:
* **calibre plugin** - the easiest: select books in calibre and click a button.
* **command line (terminal)** - the same fixing, plus checking books, renaming
  files and preparing them for Send to Kindle.

## Hyphenation
Words are hyphenated by the rules of the book's language. You can turn it off:
the "Hyphenate words" setting in the plugin, `-s` in the terminal.

By default at least 2 letters stay at the end of a line before the hyphen and
at least 2 go to the beginning of the next line. You can ask for longer parts,
from 2 to 5 letters on each side: the "Shortest part of a hyphenated word"
setting in the plugin, `--hyphen-min` in the terminal. For example with 3
letters at the beginning of the next line, "tylko" is no longer split into
"tyl-" and "ko":

```
2 letters (default)      3 letters
... a nie tyl-           ... a nie
ko to ...                tylko to ...
```

Fewer words are split, so the spaces in justified text may get wider. A
dictionary that has longer parts by itself keeps them: the setting can make
the parts longer, never shorter.

Headings (h1, h2, h3…) and centered text (e.g. a dedication, a motto) are not
hyphenated, and their soft hyphens are removed: a heading is short and a split
word in it looks like a mistake, centered text has both edges ragged anyway.

The Polish dictionary is part of epubQTools. Other languages use the dictionaries
of calibre: the plugin always has them, the terminal uses them when calibre is
installed on the computer. calibre has dictionaries for most European languages,
also for French (checked in calibre 9.21), but not for e.g. Finnish, Turkish or
Latin. epubQTools does not hyphenate a book in a language it has no dictionary
for, its own or calibre's. A book without a language is treated as Polish only
when its text looks Polish; otherwise its language is set to `und`
("undetermined") and it is not hyphenated. Send to Kindle replaces `und` with
English, so if a Kindle hyphenates such a book by itself, it uses the English
rules.

### Books in several languages
A book may have chapters in different languages, e.g. a collection of articles
saved from the web, some Polish and some English. epubQTools takes the language
of a chapter from its marking (`lang` or `xml:lang`):

| Text | What epubQTools does |
|---|---|
| English chapter in a Polish book | hyphenates it by the English rules ("neigh-bour-hood") |
| Polish chapter in an English book | hyphenates it by the Polish rules ("współ-od-po-wie-dzial-nych") |
| chapter in a language epubQTools has no dictionary for, its own or calibre's (e.g. Finnish, Latin) | does not hyphenate it |
| foreign quote inside a chapter | does not hyphenate it |
| Polish chapter marked as English by mistake | recognizes the Polish text and hyphenates it by the Polish rules |

A foreign chapter without any marking is hyphenated by the rules of the book's
language, because epubQTools does not know that it is foreign.

What counts here is the dictionary of epubQTools or calibre, not the one of the
Kindle: epubQTools decides where a word can be broken. The Kindle has its own
dictionaries only for English, German, French, Spanish, Italian, Portuguese,
Dutch, Russian, Hindi, Marathi, Gujarati, Tamil and Malayalam. A chapter in one
of these languages keeps its marking. A hyphenated chapter in another language,
e.g. Polish or Czech, loses it, because otherwise the Kindle would not hyphenate
it at all (see below).

### Kindle: an "English" book with words hyphenated the Polish way
When epubQTools hyphenates words, it removes the language of the book (`lang`,
`xml:lang`) from the `<html>` and `<body>` elements of the text files, and also
from the elements inside the page marked with the language of the book (e.g. a
frame around the whole chapter or every paragraph). Chapters and quotes in
another language [are treated differently](#books-in-several-languages). The
language in the book metadata (`dc:language`) stays.

It looks like a paradox: the Kindle takes a Polish book sent with Send to
Kindle for an English one (Amazon does it, not epubQTools – see point 3), and
still hyphenates the words **by the Polish rules**, e.g.
"współ-od-po-wie-dzial-nych". This is intended. Here is why:

1. epubQTools puts invisible hyphenation points (soft hyphens) into the words
   by the Polish rules and sets `hyphens: manual` in the styles, which means
   "break words only at these points".
2. A Kindle reading the KFX format hyphenates words at all only in text in a
   language it has its own dictionary for. The Kindle has no Polish dictionary (checked on a Paperwhite
   with software 5.20). So text marked as Polish was not hyphenated at all,
   although it had the soft hyphens.
3. Without a language in the text, the Kindle takes the language of the book
   metadata. Since mid-July 2026 Amazon's servers replace Polish with English
   there (`pl` → `en`) when a book is sent with Send to Kindle, whatever the
   EPUB says. The Kindle has an
   English dictionary, so hyphenation is turned on.
4. With `hyphens: manual` the Kindle does **not** use the English dictionary to
   find hyphenation points. It breaks words only at the points put in by
   epubQTools, that is the Polish way.

The English dictionary is only a "pass" that turns hyphenation on; where a word
is broken is decided by epubQTools. If the book metadata stays Polish, a Kindle
without a Polish dictionary still does not hyphenate the words. This is so in
books sent before mid-July 2026.

All this is about newer Kindles, which get books from Send to Kindle in the KFX
format. Older Kindles get them in the AZW3 format and use the soft hyphens
whatever the language, so on them hyphenation worked before version 1.1 too.

When hyphenation is turned off, epubQTools puts the language of the book (from
`dc:language`) on `<html>`, as in version 1.0. Then the reader hyphenates the
words itself with its own dictionary, and it takes the language from the text
first, from the book metadata only after that. Without a language in the text,
a Kindle would take the English put in by Send to Kindle and break Polish words
by the English rules (e.g. "współod-powiedzialnych"). With Polish in the text, a
Kindle without a Polish dictionary does not hyphenate the words at all.

If the publisher has already put soft hyphens in (whole words or only single
places), epubQTools removes them from the word and hyphenates the whole word
anew with its dictionary. The same happens when a book is fixed again, so the
result is the same. Only a soft hyphen where a tag cuts the word (e.g. the start
of italics) stays, because there epubQTools does not see the whole word.

## calibre plugin

### Installing
Requires calibre 6.17 or newer (https://calibre-ebook.com).
1. Download **epubQTools-calibre-VERSION.zip** from the
   [latest release](https://github.com/quiris11/epubQTools/releases/latest)
   (under "Assets"). Do not unpack it.
2. In calibre choose **Preferences → Plugins → Load plugin from file**, select the
   downloaded file and confirm the warning.
3. When calibre asks where to show the button, select **The main toolbar**.
4. Restart calibre. The **epubQTools** button is on the toolbar.

No button? Add it in **Preferences → Toolbars & menus → The main toolbar**.
To update the plugin, install the new file the same way (the settings are kept).
To remove it: **Preferences → Plugins**, select "epubQTools", **Remove plugin**.

### Using
Select books and click **epubQTools**. The arrow next to the button opens a menu:
* **Fix the selected books** - the same as the button. The fixed book becomes the
  EPUB format, the original (the oldest version of the EPUB that calibre has)
  is kept in the **Data files** of the book (file "epubQTools original.epub").
  Fixing a book again starts from the version from before the fix, not from the
  fixed EPUB. If the book was changed in calibre after the fix (e.g. converted
  or edited), fixing it again starts from the changed EPUB, so the changes are
  kept; that version is kept in the data files too (file "epubQTools before
  fix.epub"). Converting the book in calibre (e.g. to MOBI) starts from the
  fixed EPUB.
* **Undo the epubQTools fix** - brings back the EPUB from before the last fix:
  the one changed in calibre, or else the original.
* **Restore the original** - brings the original EPUB back, without the changes
  made in calibre. In calibre older than 8 the copies stay in the data files.
* **Pass to Send to Kindle…** - opens the Send to Kindle page of Amazon with
  the fixed books ready to send (see
  [Passing to Send to Kindle](#passing-to-send-to-kindle)).
* **Settings…** - what to change in the books (below).

Undoing the fix and restoring the original leave the KFX format made by the
plugin unchanged.

You can keep using calibre while the books are being fixed. At the end a window
shows the result; **Show details** shows all messages. Books with DRM cannot be
fixed and stay unchanged.

The plugin speaks the language of calibre (Polish or English).

### New versions
A few seconds after calibre starts, the plugin asks GitHub whether a newer
version of epubQTools with the calibre plugin was released (at most once a
day). If so, a window asks once whether to open the download page, and the
menu of the button shows **New version … – download…** until you install it.
To update, download the zip and load it like at the first installation. Only
the question goes to GitHub (so GitHub sees your internet address, as on any
visit to its pages), nothing about your books. Without the internet nothing is
shown and the next start of calibre tries again. You can turn it off in the
settings.

### Passing to Send to Kindle
**Pass to Send to Kindle…** opens a window with the Send to Kindle page of
Amazon (amazon.com, or another Amazon site chosen in the settings). Only the
selected books fixed by epubQTools are passed, as EPUB; the other ones are
skipped. The **Books** button at the top of the window shows how many books are
ready (e.g. "Books: 3"); click it to see their titles, the skipped books and
short instructions.
The files are named with the title of the book only, without the author.

1. Sign in to Amazon in this window. calibre remembers it, so next time you are
   already signed in.
2. On the page click the button for choosing files. The window for choosing
   files does not open - the books are added by themselves.
3. Click the button for sending on the page.

The copies of the books are removed when the window is closed. If calibre has no built-in browser (some
Linux packages of calibre), the page opens in your web browser and the folder
with the books next to it; drag the books to the page. That folder is
removed when calibre is closed.

#### Is it safe?
* **Your password goes only to Amazon.** The window shows the ordinary page of
  Amazon, connected as securely as in a web browser. The plugin does not read
  your password or anything you type on the page, and it sends nothing by
  itself - you send, with the button on the page. The code of the plugin is
  open, so anyone can check it.
* **You can see where you are.** The address of the page is always shown at the
  top of the window. A lock and "Secure connection" mean a secure connection to
  a page of Amazon. Otherwise the address is red, with a warning - then do not
  sign in.
* **Only Amazon pages.** Links leading outside Amazon open in your web browser,
  not in this window. Only a page of Amazon gets the books.
* **Send via my browser…** - for those who do not want to sign in in this
  window: it opens the Send to Kindle page in your web browser and the folder
  with the books next to it; drag the books to the page. The folder is removed
  when calibre is closed.
* **Forget the saved login** - the window remembers the Amazon login, so next
  time you do not have to sign in again; this button removes it from the
  computer. The login is stored in the calibre configuration folder, in the subfolder
  `plugins/epubQTools Send to Kindle` (the calibre configuration folder is
  usually `~/.config/calibre` on Linux, `%APPDATA%\calibre` on Windows,
  `~/Library/Preferences/calibre` on macOS). Anyone with access to that
  folder, for example through a backup or syncing, could use the login. If
  that worries you, click **Forget the saved login**
  after sending.

#### Or by email from calibre
The fixed books can also be sent with calibre's built-in sending by email, to
the Send to Kindle address of your reader (it ends in `@kindle.com`) - without
signing in to Amazon in calibre. The fixed EPUB replaces the original in the
library, so the fixed book is sent.

1. In calibre: **Preferences → Sharing books by email**. Set up sending mail
   (calibre suggests the settings of common mailboxes), add the address of your
   Kindle and in the **Formats** column type `EPUB` - otherwise calibre may send
   another format of the book or convert it to another one.
2. In your Amazon account add the address calibre sends mail from to the
   approved addresses for personal documents (*Manage Your Content and Devices →
   Preferences → Personal Document Settings*).
3. Select the books and click **Connect/share → Email to …**.

Every book goes in a separate email. With Gmail, Outlook and GMX calibre waits
about 5 minutes before every next email, so that the mail service does not take
it for spam, so 10 books take about 45 minutes to send. The setting
`public_smtp_relay_delay` in **Preferences → Tweaks** changes this delay.

**Note:** calibre stores the password of your mailbox in its configuration
folder (the file `smtp.py`) without encryption - anyone with access to that
folder can read it. Best create a separate mailbox, used only for sending books
to your Kindle, not your main email.

### KFX format (KFX Output plugin)
A book can also be copied to a Kindle as a KFX file over a USB cable, without
Send to Kindle. This is done by the [KFX Output](https://www.mobileread.com/forums/showthread.php?t=272407)
plugin (by John Howell) together with Amazon's
[Kindle Previewer](https://kdp.amazon.com/help/topic/G202131170), which runs on
Windows and macOS (on Linux see [below](#kfx-on-linux)).

On the newest readers (e.g. the Kindle Paperwhite from 2026) KFX is a better
choice than AZW3. In an AZW3 file copied over a cable the notes do not open in
a pop-up window, there is no cover, and the **Cover** menu item does not work -
the same in an AZW3 file from calibre and in one downloaded from the Send to
Kindle page. On older readers (e.g. the Kindle Voyage) AZW3 works correctly.

The usual conversion to KFX in calibre, however, gives a book
**without hyphenation**: calibre removes the soft hyphens from the text when
converting, and KFX Output leaves the Polish language in the text, where Kindle
does not hyphenate words (see [above](#kindle-an-english-book-with-words-hyphenated-the-polish-way)).

That is why the epubQTools plugin has the setting **Make also KFX**. When it is
on, after fixing a book:
1. A copy of the fixed EPUB is made for KFX Output. If hyphenation is on and
   Kindle does not hyphenate words in the language of the book (for example
   Polish), the text of the copy is marked as English (`<body lang="en">`).
   The language in the description of the book (`dc:language`) stays, so Kindle
   uses the dictionary and Wikipedia in the language of the book, and it
   hyphenates words at the places added by epubQTools. Books in languages
   Kindle knows (for example English, German) are not changed.
2. KFX Output makes the KFX file from this copy directly, without a calibre
   conversion (like `calibre-debug -r "KFX Output" -- book.epub`), as a personal
   document (PDOC).
3. The KFX file replaces the KFX format of the book in calibre, and the plugin
   writes the title, authors and cover from the calibre library into it. The
   EPUB in the library stays as it was after fixing (without the English mark).

Kindle Previewer needs about a minute or more for one book. When the KFX is not
made (for example because of an error of KFX Output), the fixed EPUB is saved
anyway, and the window with the result lists the books without KFX; the reason
is in **Show details**. Without Kindle Previewer the window says so once and the
plugin does not try to make KFX for the other books. Without the KFX Output
plugin the books are fixed without KFX.

Copy the KFX file to your Kindle over a USB cable (the `documents` folder).
Do not convert such a book to KFX with the usual calibre conversion - it would
lose the hyphenation.

### KFX on Linux
There is no Linux version of Kindle Previewer. Its Windows version can run under
Wine in a container (podman), and the script `prepare-kindle-previewer.sh`
prepares all of it. After that **Make also KFX** works the same as on Windows
and macOS. This is made only for the epubQTools plugin: the usual calibre
conversion to KFX does not use it.

You need:
- a computer with an Intel or AMD 64-bit processor (not ARM, e.g. not
  a Raspberry Pi), at least 4 GB of memory and about 6 GB of free disk space;
- podman (Fedora: `sudo dnf install podman`, Debian and Ubuntu:
  `sudo apt install podman`);
- calibre from the calibre website or from the packages of your distribution
  (calibre installed as a Flatpak or a Snap cannot start podman), with the
  KFX Output plugin.

How to do it:
1. Download Kindle Previewer **for Windows** from
   [Amazon's page](https://kdp.amazon.com/help/topic/G202131170) (the file
   `KindlePreviewerSetup.exe`) into the Downloads folder.
2. Download the script [prepare-kindle-previewer.sh](https://github.com/quiris11/epubQTools/releases/latest/download/prepare-kindle-previewer.sh).
3. Run it in a terminal: `bash ~/Downloads/prepare-kindle-previewer.sh`
4. Wait for "Done" - the first time about 10 minutes, mostly downloading Wine.
   At the end the script converts a small test book, so "Done" means that
   Kindle Previewer works.
5. In calibre turn on **Make also KFX** in the epubQTools settings.

The script needs no administrator password and installs nothing in the system:
it makes a container image with Wine (about 2.6 GB), unpacks Kindle Previewer
into `~/.local/share/epubQTools/kindle-previewer` (about 0.9 GB) and keeps the
Wine settings in a podman volume (about 1.6 GB). The Kindle Previewer installer
is not needed after that. `bash prepare-kindle-previewer.sh --remove` removes
everything it made.

To update Kindle Previewer, download the new installer to Downloads and run
the script again (about a minute). If the new version does not pass the test
conversion, the script brings back the previous one, so KFX keeps working.
A new Kindle Previewer may need a newer Wine: then run
`bash prepare-kindle-previewer.sh --update-wine` (a few minutes; it works
without the installer too).

Checked on Fedora 45 (podman 6.2, Kindle Previewer 4.0.6). Other distributions
should work the same, because Wine and Kindle Previewer run in the container,
but they were not tried. If podman does not work for a normal user (for example
on Ubuntu 24.04 and newer), the script says so; installing `uidmap`
(`sudo apt install uidmap`) usually helps.

### Settings
| Setting | Default | What it does |
|---|---|---|
| Hyphenate words | on | Hyphenates words in the language of the book. Off: words are not hyphenated by epubQTools. |
| Shortest part of a hyphenated word | 2 letters, 2 letters | How many letters at least stay *at the end of a line* before the hyphen and how many go *to the beginning of the next line*, from 2 to 5. See [Hyphenation](#hyphenation). Works only with “Hyphenate words”. |
| Add a CSS reset | off | Adds a small style file to every page of the book: the same small margins (5 pt) around the text, paragraphs without left and right margins and in the normal font size, one font for the whole text. Use it when the book looks different in every reader. Without it the book keeps its own look. |
| Text alignment | Justify text aligned to the left | *Justify text aligned to the left*: the text gets even right edges. *Align justified text to the left*: the other way round, the right edge is uneven. *No change*: the alignment stays as in the book. |
| Remove colors | off | Removes the colors of the text and the background, so the book looks the same on black-and-white readers and in the night mode. Works only when the alignment is not “No change”. |
| Left and right margin | off | Adds a margin of the given width (in pixels) on the left and right side. Works only with “Add a CSS reset”. |
| Remove embedded fonts | off | Removes the fonts of the book; the reader uses its own font. |
| Add an approximate page list (in books without one) | on | Adds page numbers (one page = about the same amount of text), so the reader can show page numbers. Books with their own page list are not changed. |
| Number of pages from the LubimyCzytac description | off | When the description of the book has the number of pages of the printed book, added by the [LubimyCzytac](https://lubimyczytac.pl) metadata plugin (its option *Number of pages*: “Książka ma 152 strony.” or “Liczba stron w książce: 152”), the page list gets exactly that many pages; the column *Pages* in calibre and the reader show that number. The pages are still approximate, only their number matches the printed book. When the number does not fit the text (for example it is of another edition), the usual pages are added. Works only with the page list. |
| Make also KFX (needs the KFX Output plugin and Kindle Previewer) | off | After fixing, makes the KFX format with hyphenation that works on Kindle. See [KFX format](#kfx-format-kfx-output-plugin). |
| Amazon site | amazon.com | The Amazon site of your account, where **Pass to Send to Kindle…** opens the Send to Kindle page. |
| Check for a new version of the plugin on GitHub (once a day) | on | See [New versions](#new-versions). Off: the plugin does not ask GitHub. |

**Restore defaults** in the settings window brings back the values above,
except the Amazon site and checking for new versions.

## Command line

### Installing
1. Install Python 3 (https://www.python.org).
2. Download "Source code (zip)" from the
   [latest release](https://github.com/quiris11/epubQTools/releases/latest)
   and unpack it, e.g. to the folder `epubQTools-1.6`.
3. Install the libraries it needs (on Windows type `py` instead of `python3`,
   here and below):
   ```
   python3 -m pip install lxml css-parser tinycss2 cssselect
   ```

### Using
The last part of the command is the folder with the books (subfolders are
included):
```
python3 epubQTools-1.6 -e ~/Books      # fix all books; the fixed books go to ~/Books/MOH
python3 epubQTools-1.6 -i -e ~/Books   # choose from a list which books to fix
python3 epubQTools-1.6 -e -j ~/Books   # fix all books, several at once (faster)
python3 epubQTools-1.6 -q ~/Books      # check the books and list their problems
```
Books already fixed are skipped (`-f` fixes them again).

Options can be joined, e.g. `-n -e -t` renames the originals, fixes them and
prepares them for Send to Kindle. `-h` lists all options in short.

#### What to do
| Option | What it does |
|---|---|
| `-e` | Fixes the books and hyphenates words. The fixed copy `Name_moh.epub` is saved in the `MOH` folder inside the folder with the books (books from subfolders get the same subfolders in `MOH`). The original is not changed. |
| `-q` | Checks the books and lists their problems: errors in the files and styles, problems with the cover, a missing author, title or language, fonts which readers cannot open… Nothing is changed. |
| `-p` | Checks the books with EpubCheck, the official EPUB checker (see [Extra tools](#extra-tools-optional)). Nothing is changed. |
| `-k` | Converts the fixed books to MOBI files for old Kindles, with kindlegen (see [Extra tools](#extra-tools-optional)). The MOBI file is saved next to the fixed book. |
| `-n` | Renames the **original** files to "Author - Title.epub", with the author and the title written in the book. If such a file already exists, " (1)" is added. First repairs the file the same way as `--fix-missing-container` (e.g. `kindlegensrc.epub` taken out of a MOBI file). |
| `-t` | Copies the fixed books to the `TS2K` folder as "Title.epub" (without the author and without `_moh`), ready to send with Send to Kindle. Needs file names "Author - Title", so use it with `-n`. The folder is emptied first (with `-i` only the selected books are replaced). |
| `--author "Surname, First Name"` | Changes the author written in the **original** book. Only with `-i` and one book. |
| `--title "Title"` | Changes the title written in the **original** book. Only with `-i` and one book. |

#### Which books
| Option | What it does |
|---|---|
| `-i` | Shows the list of books to choose from. With numbers it takes the books with these numbers from the list: `-i 3`, `-i 1,3,5-7`. |
| `-m` | With `-q` or `-p`: checks the fixed books (`_moh.epub`) instead of the originals. |
| `-f` | Fixes (`-e`) or converts (`-k`) again the books done before, replacing the earlier results. |

#### Faster
| Option | What it does |
|---|---|
| `-j [N]` | With `-e` or `-p`: works on N books at once, which is faster on a computer with several processors. Without N: as many books at once as the computer has processors (`-h` shows how many). The messages are the same and in the same order as without `-j`. The other steps (`-n`, `-t`, `-k`, `-q`) still go one book at a time. Every book done at once needs its own memory (with `-p` also its own Java), so if the computer slows down, give a smaller N, e.g. `-j 4`. |

#### How to fix (with `-e`)
In the terminal the CSS reset is on; `-c` gives the same result as the plugin
with its default settings. Each option is
explained in more detail in the [plugin settings](#settings).

| Option | What it does |
|---|---|
| `-s` | Does not hyphenate words. |
| `--hyphen-min L/R` | The shortest part of a hyphenated word: L letters at the end of a line, R letters at the beginning of the next one, from 2 to 5 (default `2/2`), e.g. `--hyphen-min 2/3`. Not with `-s`. |
| `-c` | Does not add the CSS reset (the book keeps its own look). |
| `--skip-justify` | Leaves the text alignment as in the book (normally text aligned to the left gets justified). |
| `--left` | Aligns justified text to the left (test version). |
| `--remove-colors` | Removes the colors of the text and the background. Not with `--skip-justify`. |
| `--remove-fonts` | Removes the fonts of the book; the reader uses its own font. |
| `--book-margin NUMBER` | Adds a left and right margin of NUMBER pixels. Not with `-c`. |
| `--skip-page-list` | Does not add approximate page numbers. |
| `--fix-missing-container` | Repairs a book which does not open because the file telling where the content is (`container.xml`) is missing or the file type entry (`mimetype`) is wrong. Changes the **original** file. `-n` does the same when renaming. |

#### What to report (with `-q`)
| Option | What it does |
|---|---|
| `-u` | Reports only style errors, without warnings (things which cause problems only in some readers). |
| `-w` | Does not report fonts saved with an unusual file type. |
| `--list-fonts` | Lists all fonts of every book. |
| `-a` | Prints every problem in one line beginning with the file name (easy to sort or search). |

#### Messages and tools
| Option | What it does |
|---|---|
| `-v` | Shows all messages, also about every change. Normally only problems are shown. |
| `-l [FOLDER]` | Saves all messages to the file `eQT-DATE.log`, in the given folder or in the folder with the books. |
| `--tools FOLDER` | Where to look for EpubCheck and kindlegen (see below). |
| `-d` | With `-k`: smaller MOBI files, but a slower conversion. |
| `-V` | Shows the version of epubQTools. |
| `-h` | Shows all options in short. |

In a terminal the messages have colors: red for errors, yellow for warnings,
grey for style warnings (usually many and less important, so they do not hide
the other ones), green for what went well. The file from `-l` has no colors.
The environment variable `NO_COLOR` turns the colors off.

### Extra tools (optional)
* **EpubCheck** (`-p`) - the official EPUB checker, needs Java. Put its zip file
  (not unpacked) into the tools folder. Messages already analysed and found
  harmless (most often mistakes of the publisher's file that readers don't
  mind) are yellow instead of red and get a short explanation under them
  (`= known: ...`), and the summary of the book says whether all its
  messages are known. The list is in
  [lib/resources/epubcheck_known.txt](lib/resources/epubcheck_known.txt) -
  if you think an explanation is wrong, please open an issue.
* **kindlegen** (`-k`) - converts the fixed books to MOBI for old Kindles. Put
  the program into the tools folder (it is also found when it is installed in
  the system).

The tools folder is `~/.local/share/epubQTools/` on Linux and macOS and
`%LOCALAPPDATA%\epubQTools\` on Windows (another one: `--tools FOLDER`).

## On the blog (in Polish)
- [Pop-up footnotes on Kindle: five rules I learned after a month of tests](https://blog.blaut.biz/2026/12/przypisy-w-dymkach-na-kindle-piec-zasad-ktore-poznalem-po-miesiacu-prob.html)
- [Where page numbers in books sent to Kindle come from – and how to add them where there are none](https://blog.blaut.biz/2026/10/skad-sie-biora-numery-stron-w-ksiazkach-wyslanych-na-kindle-i-jak-je-dodac-tam-gdzie-ich-nie-ma.html)
- [After the epubQTools 1.3 post: why an AZW3 copied by cable lost pop-up notes and the cover](https://blog.blaut.biz/2026/12/po-wpisie-o-epubqtools-1-3-dlaczego-azw3-wgrany-kablem-stracil-dymki-i-okladke.html)
- Posts about each version: [1.0](https://blog.blaut.biz/2026/11/epubqtools-1-0-poprawianie-e-bookow-teraz-takze-jednym-kliknieciem-w-calibre.html) · [1.1](https://blog.blaut.biz/2026/11/epubqtools-1-1-polskie-e-booki-bez-dziur-miedzy-slowami-takze-na-nowszych-kindle.html) · [1.2](https://blog.blaut.biz/2026/11/epubqtools-1-2-send-to-kindle-we-wtyczce-strony-jak-w-ksiazce-papierowej.html) · [1.2.1](https://blog.blaut.biz/2026/12/epubqtools-1-2-1-poprawka-dzielenia-wyrazow-na-nowszych-kindle.html) · [1.3](https://blog.blaut.biz/2026/12/epubqtools-1-3-kfx-z-dzielenie-wyrazow-zamiast-okrojonego-azw3-na-najnowszych-kindle.html) · [1.4](https://blog.blaut.biz/2026/12/epubqtools-1-4-wiecej-o-dzieleniu-wyrazow-cofanie-poprawki-i-kfx-na-linuksie.html) · [1.5](https://blog.blaut.biz/2026/12/epubqtools-1-5-dedykacje-i-tytuly-rozdzialow-bez-podzielonych-wyrazow.html) · [1.6](https://blog.blaut.biz/2026/12/epubqtools-1-6-wyrazy-dzielone-tak-jak-lubisz.html)

## License
epubQTools is free software under the GNU Affero General Public License,
version 3 or later (the file [LICENSE](LICENSE)): everyone may use it, read and
change the code, and pass it on, also changed, as long as the code goes with
it under the same license. A few parts come from other authors and keep their
own licenses (GPL 3, LGPL, BSD): calibre code, hyphenation and the Polish
hyphenation dictionary, tinycss2 and cssselect in the calibre plugin. They are listed in
[NOTICE](NOTICE), and the license texts are in [licenses/](licenses/).
