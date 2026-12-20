# -*- coding: utf-8 -*-
#
# This file is part of epubQTools, licensed under GNU Affero GPLv3 or later.
# Copyright © Robert Błaut. See NOTICE for more information.
#

"""Texts of the plugin in the language of the calibre interface: English
in the code, Polish in POLISH below, other languages get English. Plain
Python (calibre is only asked for its language), so it can be tested
without calibre."""

POLISH = {
    # __init__.py: description in Preferences > Plugins
    'Fixes the selected EPUB books like “epubQTools -e”. The fixed version '
    'becomes the EPUB format, the original is kept in the data files of '
    'the book.':
    'Poprawia zaznaczone książki EPUB tak jak „epubQTools -e”. Poprawiona '
    'wersja staje się formatem EPUB, oryginał zostaje w plikach danych '
    'książki.',

    # action.py: toolbar button and its menu
    'Fix the selected EPUB books (like epubQTools -e)':
    'Popraw zaznaczone książki EPUB (jak epubQTools -e)',
    'Fix the selected books': 'Popraw zaznaczone książki',
    'Undo the epubQTools fix': 'Cofnij poprawkę epubQTools',
    'Restore the original': 'Przywróć oryginał',
    'Settings…': 'Ustawienia…',
    'Download the new version…': 'Pobierz nową wersję…',

    # action.py: new version on GitHub
    'New version %s – download…': 'Nowa wersja %s – pobierz…',
    'A new version of epubQTools is available: %s (you have %s). Open the '
    'download page?':
    'Jest nowa wersja epubQTools: %s (masz %s). Otworzyć stronę '
    'pobierania?',

    # action.py: fixing
    'No book is selected.': 'Nie zaznaczono żadnej książki.',
    'None of the selected books has the EPUB format.':
    'Żadna z zaznaczonych książek nie ma formatu EPUB.',
    'epubQTools: fixing books (%d)': 'epubQTools: poprawianie książek (%d)',
    'epubQTools: fixing books (%d)…':
    'epubQTools: poprawianie książek (%d)…',
    'epubQTools: unexpected error': 'epubQTools: nieoczekiwany błąd',
    'Another library was opened while working – the fixed books were not '
    'saved.':
    'W trakcie pracy otwarto inną bibliotekę – poprawione książki nie '
    'zostały zapisane.',

    # action.py: window with the result
    'Fixed: %d of %d': 'Poprawione: %d z %d',
    'Saved, but with problems (see details):':
    'Zapisane, ale z problemami (zob. szczegóły):',
    'Could not be fixed (no changes in the library):':
    'Nie udało się poprawić (bez zmian w bibliotece):',
    'Removed from the library while working:':
    'Usunięte z biblioteki w trakcie pracy:',
    'Without the EPUB format (skipped):': 'Bez formatu EPUB (pominięte):',

    # action.py: KFX
    '“Make also KFX” is on in the settings, but the KFX Output plugin is '
    'not installed or is disabled. The books will be fixed without KFX.':
    'W ustawieniach jest włączone „Zrób też KFX”, ale wtyczka KFX Output '
    'nie jest zainstalowana albo jest wyłączona. Książki zostaną '
    'poprawione bez KFX.',
    'epubQTools: fixing books and making KFX (%d)':
    'epubQTools: poprawianie książek i robienie KFX (%d)',
    'KFX made: %d': 'Zrobione KFX: %d',
    'KFX was not made: Kindle Previewer was not found. Install it '
    '(kdp.amazon.com/help/topic/G202131170) and fix the books again.':
    'KFX nie powstał: nie znaleziono programu Kindle Previewer. '
    'Zainstaluj go (kdp.amazon.com/help/topic/G202131170) i popraw '
    'książki jeszcze raz.',
    'KFX was not made: Kindle Previewer is not prepared. On Linux it is '
    'prepared with the script %s (how to do it: %s); then fix the books '
    'again.':
    'KFX nie powstał: Kindle Previewer nie jest przygotowany. Na Linuksie '
    'przygotowuje go skrypt %s (jak to zrobić: %s); potem popraw książki '
    'jeszcze raz.',
    'https://github.com/quiris11/epubQTools#kfx-on-linux':
    'https://github.com/quiris11/epubQTools/blob/master/README.pl.md'
    '#kfx-na-linuksie',
    'EPUB saved, KFX not made (see details):':
    'EPUB zapisany, KFX nie powstał (zob. szczegóły):',
    'Writing the metadata to the KFX': 'Zapisywanie metadanych w KFX',

    # action.py: restoring the original
    'The selected books have no original saved by epubQTools.':
    'Zaznaczone książki nie mają oryginału zachowanego przez epubQTools.',
    'Restore the original in the selected books (%d)? The fixed EPUB will '
    'be replaced with the original saved by epubQTools.':
    'Przywrócić oryginał w zaznaczonych książkach (%d)? Poprawiona wersja '
    'EPUB zostanie zastąpiona oryginałem zachowanym przez epubQTools.',
    'The KFX format stays unchanged.': 'Format KFX zostaje bez zmian.',
    'epubQTools: original restored (%d)':
    'epubQTools: przywrócono oryginał (%d)',
    'The changes made in calibre before the fix (e.g. a conversion) will '
    'be lost too.':
    'Zmiany zrobione w calibre przed poprawką (np. konwersja) też znikną.',

    # action.py: undoing the fix
    'Undo the epubQTools fix in the selected books (%d)? The fixed EPUB '
    'will be replaced with the EPUB from before the fix: the one changed '
    'in calibre (e.g. converted) or else the original.':
    'Cofnąć poprawkę epubQTools w zaznaczonych książkach (%d)? Poprawiona '
    'wersja EPUB zostanie zastąpiona wersją sprzed poprawki: zmienioną w '
    'calibre (np. przekonwertowaną), a jeśli takiej nie ma – oryginałem.',
    'epubQTools: fix undone (%d): the EPUB from before the fix – %d, the '
    'original – %d':
    'epubQTools: cofnięto poprawkę (%d): wersja sprzed poprawki – %d, '
    'oryginał – %d',

    # action.py, sendtokindle.py: passing to Send to Kindle
    'Pass to Send to Kindle…': 'Przekaż do Send to Kindle…',
    'None of the selected books was fixed by epubQTools – fix them first.':
    'Żadna z zaznaczonych książek nie została poprawiona przez epubQTools '
    '– najpierw je popraw.',
    'calibre has no built-in browser, so the page was opened in your web '
    'browser and the folder with the books (%d) next to it. Drag the books '
    'to the page and click the button for sending.':
    'calibre nie ma wbudowanej przeglądarki, więc strona otworzyła się '
    'w Twojej przeglądarce, a obok folder z książkami (%d). Przeciągnij '
    'książki na stronę i kliknij przycisk wysyłania.',
    'Skipped – not fixed by epubQTools:':
    'Pominięte – niepoprawione przez epubQTools:',
    'Ready to send (%d): %s': 'Gotowe do wysłania (%d): %s',
    'Books: %d': 'Książki: %d',
    'Books: %d (skipped: %d)': 'Książki: %d (pominięte: %d)',
    'Show the books and how to send them': 'Pokaż książki i jak je wysłać',
    'Skipped – not fixed by epubQTools (%d): %s':
    'Pominięte – niepoprawione przez epubQTools (%d): %s',
    'Click the button for choosing files on the page – the books are added '
    'by themselves – and then the button for sending.':
    'Kliknij na stronie przycisk wybierania plików – książki dodadzą się '
    'same – a potem przycisk wysyłania.',
    'Send via my browser…': 'Wyślij przez moją przeglądarkę…',
    'For sending without logging in here: opens the page in your web '
    'browser and the folder with the books next to it – drag the books to '
    'the page.':
    'Do wysyłania bez logowania się tutaj: otwiera stronę w Twojej '
    'przeglądarce, a obok folder z książkami – przeciągnij książki na '
    'stronę.',
    'Forget the saved login': 'Usuń zapamiętane logowanie',
    'Prefer not to log in here? Use “Send via my browser…”.':
    'Wolisz nie logować się tutaj? Użyj przycisku „Wyślij przez moją '
    'przeglądarkę…”.',
    'Removes the Amazon login remembered on this computer.':
    'Usuwa zapamiętane na tym komputerze logowanie do Amazona.',
    'Secure connection: %s': 'Bezpieczne połączenie: %s',
    '%s – not a secure Amazon page, do not log in here':
    '%s – to nie jest bezpieczna strona Amazona, nie loguj się tutaj',
    'You log in directly on the Amazon page. The plugin does not read your '
    'password and sends nothing by itself – its code is open.':
    'Logujesz się bezpośrednio na stronie Amazona. Wtyczka nie czyta hasła '
    'i sama niczego nie wysyła – jej kod jest otwarty.',
    'The page was opened in your web browser and the folder with the books '
    'next to it. Drag the books to the page and click the button for '
    'sending. The folder is removed when calibre is closed.':
    'Strona otworzyła się w Twojej przeglądarce, a obok folder z książkami. '
    'Przeciągnij książki na stronę i kliknij przycisk wysyłania. Folder '
    'zostanie usunięty po zamknięciu calibre.',
    'The Amazon login remembered on this computer was removed.':
    'Usunięto zapamiętane na tym komputerze logowanie do Amazona.',

    # config.py: settings window
    'Hyphenation': 'Dzielenie wyrazów',
    'Hyphenate words': 'Dziel wyrazy',
    'Shortest part of a hyphenated word:':
    'Najkrótszy kawałek dzielonego wyrazu:',
    'How many letters at least stay at the end of a line before the '
    'hyphen and how many go to the beginning of the next line. E.g. with '
    '3 letters at the beginning of the next line “tylko” is not divided '
    'into “tyl-” and “ko”; with 3 letters on both sides “sobie” is not '
    'divided into “so-” and “bie” either.':
    'Ile liter co najmniej zostaje na końcu wiersza przed łącznikiem i ile '
    'przechodzi na początek następnego wiersza. Np. przy 3 literach na '
    'początku następnego wiersza „tylko” nie zostanie podzielone na „tyl-” '
    'i „ko”; przy 3 literach po obu stronach także „sobie” nie zostanie '
    'podzielone na „so-” i „bie”.',
    'at the end of a line:': 'na końcu wiersza:',
    'at the beginning of the next line:': 'na początku następnego wiersza:',
    '2 letters (default)': '2 litery (domyślnie)',
    '3 letters': '3 litery',
    '4 letters': '4 litery',
    '5 letters': '5 liter',
    'Text appearance': 'Wygląd tekstu',
    'Add a CSS reset': 'Dołącz reset CSS',
    'Without this option a hyphenated book gets only the CSS “hyphens: '
    'manual”.':
    'Bez tej opcji książka dzielona dostaje tylko CSS „hyphens: manual”.',
    'Text alignment:': 'Wyrównanie tekstu:',
    'Justify text aligned to the left':
    'Wyjustuj tekst wyrównany do lewej',
    'Align justified text to the left':
    'Wyrównaj do lewej tekst wyjustowany',
    'No change': 'Bez zmian',
    'Remove colors': 'Usuń kolory',
    'Colors are removed when the alignment is changed, so this option '
    'works only when the alignment is not “No change”.':
    'Kolory są usuwane przy zmianie wyrównania, więc ta opcja działa tylko '
    'wtedy, gdy wyrównanie nie jest „Bez zmian”.',
    'Left and right margin:': 'Margines lewy i prawy:',
    'Remove embedded fonts': 'Usuń wbudowane fonty',
    'Other': 'Inne',
    'Add an approximate page list (in books without one)':
    'Dodaj przybliżoną listę stron (w książkach bez niej)',
    'Number of pages from the LubimyCzytac description':
    'Liczba stron z opisu LubimyCzytać',
    'When the description of the book has the number of pages added by '
    'the LubimyCzytac metadata plugin (“Książka ma 152 strony.”), the page '
    'list gets that many pages. The pages are still approximate, only '
    'their number matches the printed book.':
    'Gdy opis książki ma liczbę stron dopisaną przez wtyczkę pobierania '
    'danych LubimyCzytać („Książka ma 152 strony.”), lista stron ma tyle '
    'stron. Strony nadal są przybliżone, tylko ich liczba zgadza się '
    'z książką papierową.',
    'The margin is written to the CSS reset, so this option works only '
    'with “Add a CSS reset”.':
    'Margines jest zapisywany w resecie CSS, więc ta opcja działa tylko '
    'z „Dołącz reset CSS”.',
    'KFX format for Kindle': 'Format KFX dla Kindle',
    'On Linux, Kindle Previewer must first be prepared with the script %s '
    '– <a href="%s">how to do it</a>':
    'Na Linuksie Kindle Previewer trzeba najpierw przygotować skryptem %s '
    '– <a href="%s">jak to zrobić</a>',
    'Make also KFX (needs the KFX Output plugin and Kindle Previewer)':
    'Zrób też KFX (wymaga wtyczki KFX Output i programu Kindle '
    'Previewer)',
    'After fixing, the KFX Output plugin makes the KFX format from the '
    'fixed EPUB, with hyphenation that works on Kindle. The KFX of the '
    'book is replaced; the EPUB in the library stays as it is. Kindle '
    'Previewer needs about a minute or more for one book.':
    'Po poprawieniu wtyczka KFX Output robi z poprawionego EPUB format '
    'KFX z dzieleniem wyrazów działającym na Kindle. KFX książki zostaje '
    'zastąpiony, EPUB w bibliotece zostaje bez zmian. Kindle Previewer '
    'potrzebuje na jedną książkę około minuty lub więcej.',
    'Passing to Send to Kindle': 'Przekazywanie do Send to Kindle',
    'Amazon site:': 'Strona Amazona:',
    'The site of your Amazon account, where “Pass to Send to Kindle…” '
    'opens the Send to Kindle page.':
    'Strona Twojego konta Amazon, na której „Przekaż do Send to Kindle…” '
    'otwiera stronę Send to Kindle.',
    'New versions': 'Nowe wersje',
    'Check for a new version of the plugin on GitHub (once a day)':
    'Sprawdzaj nową wersję wtyczki na GitHubie (raz dziennie)',
    'calibre asks GitHub once a day whether a newer version of epubQTools '
    'was released. Nothing about your books is sent.':
    'calibre raz dziennie pyta GitHuba, czy wyszła nowsza wersja '
    'epubQTools. Nic o Twoich książkach nie jest wysyłane.',
    'Restore defaults': 'Przywróć domyślne',
    'Settings like “-c -e” in the terminal.':
    'Ustawienia jak „-c -e” w terminalu.',
}

TRANSLATIONS = {'pl': POLISH}


def language():
    """Language of the calibre interface, e.g. 'pl' or 'pt_BR' ('en'
    outside calibre)."""
    try:
        from calibre.utils.localization import get_lang
    except ImportError:
        return 'en'
    return get_lang() or 'en'


def tr(text, lang=None):
    """text (English) in the language of calibre, or in lang."""
    lang = (lang or language()).replace('-', '_').split('_')[0].lower()
    return TRANSLATIONS.get(lang, {}).get(text, text)
