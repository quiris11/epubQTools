epubQTools [![Release](https://img.shields.io/github/release/quiris11/epubqtools.svg)](https://github.com/quiris11/epubqtools/releases/latest)
==========

<p align="center">
  <a href="README.md"><img alt="English" src="https://img.shields.io/badge/English-lightgrey?style=for-the-badge"></a>
  <a href="README.pl.md"><img alt="Polski" src="https://img.shields.io/badge/Polski-0969da?style=for-the-badge"></a>
</p>

epubQTools poprawia książki EPUB tak, żeby dobrze się je czytało, przede
wszystkim na czytnikach Kindle (Send to Kindle).

## Co robi
* poprawia błędy, które psują czytanie: zepsute style, okładki, linki, puste
  tytuły, spis treści, spacje w nazwach plików wewnątrz książki (zamienia je
  na `_`, bo niektóre czytniki takich plików nie otwierają)
* sprawia, że przypisy otwierają się na Kindle w okienku
* dzieli wyrazy w języku książki (zob. niżej)
* dodaje przybliżone numery stron do książek, które ich nie mają
* w polskich książkach nie zostawia pojedynczych liter (np. „w”, „i”, „z”) na
  końcu linii – przenosi je razem z następnym wyrazem; w tekście rozstrzelonym
  (np. „t o   j e s t”) wyrazy się przy tym nie zlewają
* usuwa teksty i strony dodawane przez niektóre księgarnie (ukryte napisy,
  strony o zbiórkach i wsparciu, ciągi niewidocznych znaków, które starsze
  Kindle pokazują jako kwadraciki)
* sprawia, że czytnik może odczytać wbudowane fonty (odszyfrowuje zaciemnione
  fonty)

Oryginalna książka nie jest zmieniana: poprawiona książka to nowy plik (w calibre
nowa wersja książki, a oryginał zostaje zachowany).

Można z niego korzystać na dwa sposoby:
* **wtyczka do calibre** – najprościej: zaznaczasz książki w calibre i klikasz
  przycisk.
* **wiersz poleceń (terminal)** – to samo poprawianie, a do tego sprawdzanie
  książek, zmiana nazw plików i przygotowanie ich do Send to Kindle.

## Dzielenie wyrazów
Wyrazy są dzielone według zasad języka książki. Można to wyłączyć: we wtyczce
ustawieniem „Dziel wyrazy”, w terminalu opcją `-s`.

Domyślnie na końcu wiersza przed łącznikiem zostają co najmniej 2 litery
i co najmniej 2 przechodzą na początek następnego wiersza. Można zażądać
dłuższych kawałków, od 2 do 5 liter przed łącznikiem i po nim: we wtyczce
ustawieniem „Najkrótszy kawałek dzielonego wyrazu”, w terminalu opcją
`--hyphen-min`.
Na przykład przy 3 literach na początku następnego wiersza „tylko” nie jest
już dzielone na „tyl-” i „ko”:

```
2 litery (domyślnie)     3 litery
... a nie tyl-           ... a nie
ko to ...                tylko to ...
```

Dzielonych wyrazów jest mniej, więc odstępy w wyjustowanym tekście mogą być
szersze. Słownik, który sam ma dłuższe kawałki, zachowuje je: ustawienie może
kawałki wydłużyć, nigdy skrócić.

Nagłówki (h1, h2, h3…) i tekst wyśrodkowany (np. dedykacja, motto) nie są
dzielone, a ich miękkie łączniki są usuwane: nagłówek jest krótki i podzielony
w nim wyraz wygląda jak błąd, a tekst wyśrodkowany i tak ma oba brzegi nierówne.

Słownik polski jest częścią epubQTools. Inne języki korzystają ze słowników
calibre: wtyczka ma je zawsze, a terminal używa ich wtedy, gdy calibre jest
zainstalowany na komputerze. calibre ma słowniki większości języków europejskich,
także francuskiego (sprawdzone w calibre 9.21), ale nie ma np. fińskiego,
tureckiego i łacińskiego. Książki w języku, do którego słownika nie ma ani
epubQTools, ani calibre, nie są dzielone. Książka bez języka jest traktowana jak
polska tylko wtedy, gdy jej tekst wygląda na polski; inaczej dostaje język `und`
(„nieokreślony”) i nie jest dzielona. Send to Kindle zamienia `und` na angielski, więc jeśli
Kindle dzieli taką książkę sam, to według zasad angielskich.

### Książki w kilku językach
Książka może mieć rozdziały w różnych językach, np. zbiór artykułów zapisanych
z internetu, część po polsku, część po angielsku. epubQTools bierze język
rozdziału z jego oznaczenia (`lang` albo `xml:lang`):

| Tekst | Co robi epubQTools |
|---|---|
| angielski rozdział w polskiej książce | dzieli go według zasad angielskich („neigh-bour-hood”) |
| polski rozdział w angielskiej książce | dzieli go według zasad polskich („współ-od-po-wie-dzial-nych”) |
| rozdział w języku, do którego słownika nie ma ani epubQTools, ani calibre (np. fiński, łacina) | nie dzieli go |
| obcy cytat w środku rozdziału | nie dzieli go |
| polski rozdział omyłkowo oznaczony jako angielski | rozpoznaje polski tekst i dzieli go według zasad polskich |

Obcy rozdział bez żadnego oznaczenia jest dzielony według zasad języka książki,
bo epubQTools nie wie, że jest obcy.

Liczy się tu słownik epubQTools albo calibre, a nie słownik w Kindle: o tym,
gdzie można podzielić wyraz, decyduje epubQTools. Kindle ma własne słowniki tylko
do języków: angielskiego, niemieckiego, francuskiego, hiszpańskiego, włoskiego,
portugalskiego, niderlandzkiego, rosyjskiego, hindi, marathi, gudżarati,
tamilskiego i malajalam. Rozdział w jednym z nich zachowuje swoje oznaczenie.
Podzielony rozdział w innym języku, np. polskim albo czeskim, traci je, bo
inaczej Kindle nie dzieliłby go wcale (patrz niżej).

### Kindle: książka „po angielsku”, a wyrazy dzielone po polsku
Gdy epubQTools dzieli wyrazy, usuwa oznaczenie języka książki (`lang`,
`xml:lang`) z elementów `<html>` i `<body>` w plikach z tekstem, a także
z elementów w środku strony oznaczonych językiem książki (np. ramki wokół
całego rozdziału albo każdego akapitu). Rozdziały i cytaty w innym języku
[są traktowane inaczej](#książki-w-kilku-językach). Język w opisie
książki (`dc:language`) zostaje.

Wygląda to na paradoks: Kindle uznaje polską książkę wysłaną przez Send to Kindle
za angielską (robi to Amazon, nie epubQTools – patrz punkt 3), a mimo to dzieli
wyrazy **według polskich zasad**, np.
„współ-od-po-wie-dzial-nych”. Tak ma być. Oto dlaczego:

1. epubQTools wstawia w wyrazy niewidoczne miejsca podziału (miękkie łączniki)
   według zasad polskich i ustawia w stylach `hyphens: manual`, czyli „dziel
   tylko w tych miejscach”.
2. Kindle czytający format KFX w ogóle dzieli wyrazy tylko w tekście w języku,
   dla którego ma własny słownik. Słownika polskiego Kindle nie ma (sprawdzone na Paperwhite
   z oprogramowaniem 5.20). Tekst oznaczony jako polski nie był więc dzielony
   wcale, choć miękkie łączniki w nim były.
3. Bez oznaczenia języka w tekście Kindle bierze język z opisu książki.
   Od połowy lipca 2026 serwery Amazona przy wysyłce przez Send to Kindle
   zamieniają tam polski na angielski (`pl` → `en`), bez względu na to, co jest
   w EPUB-ie. Słownik angielski Kindle ma,
   więc dzielenie się włącza.
4. Przy `hyphens: manual` Kindle **nie używa** słownika angielskiego do
   wyznaczania podziałów. Dzieli tylko w miejscach wstawionych przez epubQTools,
   czyli po polsku.

Słownik angielski jest tu tylko „przepustką”, która włącza dzielenie, a o tym,
gdzie wyraz zostanie podzielony, decyduje epubQTools. Jeśli w opisie książki
zostanie polski, Kindle bez polskiego słownika nadal nie podzieli wyrazów. Tak
jest w książkach wysłanych przed połową lipca 2026.

Wszystko to dotyczy nowszych czytników Kindle, które dostają książki z Send to
Kindle w formacie KFX. Starsze czytniki dostają je w formacie AZW3 i używają
miękkich łączników bez względu na język, więc na nich dzielenie działało także
przed wersją 1.1.

Gdy dzielenie jest wyłączone, epubQTools wpisuje na `<html>` język książki
(z `dc:language`), tak jak w wersji 1.0. Wtedy wyrazy dzieli sam czytnik według
własnego słownika, a język bierze najpierw z tekstu, dopiero potem z opisu
książki. Gdyby w tekście nie było języka, Kindle wziąłby angielski wpisany przez
Send to Kindle i podzieliłby polskie wyrazy według zasad angielskich (np.
„współod-powiedzialnych”). Z polskim językiem w tekście Kindle bez polskiego
słownika nie dzieli wyrazów wcale.

Jeśli wydawca już wstawił miękkie łączniki (całe wyrazy albo tylko pojedyncze
miejsca), epubQTools usuwa je z wyrazu i dzieli cały wyraz od nowa swoim
słownikiem. Tak samo przy ponownym poprawianiu, więc wynik jest ten sam.
Zostaje tylko miękki łącznik w miejscu, w którym wyraz rozcina znacznik (np.
początek kursywy), bo tam epubQTools nie widzi całego wyrazu.

## Wtyczka do calibre

### Instalacja
Potrzebny jest calibre 6.17 lub nowszy (https://calibre-ebook.com).
1. Pobierz plik **epubQTools-calibre-WERSJA.zip** z
   [najnowszego wydania](https://github.com/quiris11/epubQTools/releases/latest)
   (w części „Assets”). Nie rozpakowuj go.
2. W calibre wybierz **Ustawienia → Wtyczki → Wczytaj wtyczkę z pliku**, wskaż
   pobrany plik i potwierdź ostrzeżenie.
3. Gdy calibre zapyta, gdzie pokazać przycisk, zaznacz **Główny pasek narzędzi**.
4. Uruchom calibre ponownie. Przycisk **epubQTools** jest na pasku narzędzi.

Nie ma przycisku? Dodaj go w **Ustawienia → Paski narzędzi i menu → Główny pasek
narzędzi**.
Aktualizacja: zainstaluj nowy plik tak samo (ustawienia zostają).
Usunięcie: **Ustawienia → Wtyczki**, zaznacz „epubQTools”, **Usuń wtyczkę**.

### Używanie
Zaznacz książki i kliknij **epubQTools**. Strzałka obok przycisku otwiera menu:
* **Popraw zaznaczone książki** – to samo co przycisk. Poprawiona książka staje
  się formatem EPUB, a oryginał (najstarsza wersja EPUB, jaką ma calibre)
  zostaje w **plikach danych** książki (plik „epubQTools original.epub”).
  Ponowne poprawianie zaczyna się od wersji sprzed poprawki, nie od
  poprawionego EPUB. Jeśli po poprawce książkę zmieniono w calibre (np.
  przekonwertowano albo edytowano), ponowne poprawianie zaczyna się od
  zmienionego EPUB, więc zmiany zostają; ta wersja też trafia do plików danych
  (plik „epubQTools before fix.epub”). Konwersja książki w calibre (np. do
  MOBI) zaczyna się od poprawionego EPUB.
* **Cofnij poprawkę epubQTools** – przywraca EPUB sprzed ostatniej poprawki:
  zmieniony w calibre, a jeśli takiego nie ma – oryginał.
* **Przywróć oryginał** – przywraca oryginalny EPUB, bez zmian zrobionych
  w calibre. W calibre starszym niż 8 kopie zostają w plikach danych.
* **Przekaż do Send to Kindle…** – otwiera stronę Send to Kindle Amazona
  z poprawionymi książkami gotowymi do wysłania (zob.
  [Przekazywanie do Send to Kindle](#przekazywanie-do-send-to-kindle)).
* **Ustawienia…** – co zmieniać w książkach (niżej).

Cofnięcie poprawki i przywrócenie oryginału nie zmieniają formatu KFX zrobionego
przez wtyczkę.

W czasie poprawiania można dalej korzystać z calibre. Na koniec okienko pokazuje
wynik; **Pokaż szczegóły** pokazuje wszystkie komunikaty. Książek z DRM nie da się
poprawić – zostają bez zmian.

Wtyczka mówi językiem calibre (po polsku albo po angielsku).

### Nowe wersje
Kilka sekund po uruchomieniu calibre wtyczka pyta GitHuba, czy wyszła nowsza
wersja epubQTools z wtyczką do calibre (najwyżej raz dziennie). Jeśli tak,
okienko raz pyta, czy otworzyć stronę pobierania, a w menu przycisku jest
**Nowa wersja … – pobierz…**, dopóki jej nie zainstalujesz. Żeby zaktualizować,
pobierz zip i wczytaj go tak jak przy pierwszej instalacji. Do GitHuba idzie
tylko to pytanie (GitHub widzi więc Twój adres internetowy, jak przy każdym
wejściu na jego strony), nic o Twoich książkach. Bez internetu nic się nie
pokazuje, a przy następnym uruchomieniu calibre wtyczka spróbuje znowu. Można to
wyłączyć w ustawieniach.

### Przekazywanie do Send to Kindle
**Przekaż do Send to Kindle…** otwiera okno ze stroną Send to Kindle Amazona
(amazon.com albo inna strona Amazona wybrana w ustawieniach). Przekazywane są
tylko zaznaczone książki poprawione przez epubQTools, jako EPUB; pozostałe są
pomijane. Przycisk **Książki** u góry okna pokazuje, ile książek jest gotowych
(np. „Książki: 3”); po jego kliknięciu pokazują się ich tytuły, pominięte
książki i krótka instrukcja. Pliki mają w nazwie sam tytuł książki, bez autora.

1. Zaloguj się do Amazona w tym oknie. calibre to zapamiętuje, więc następnym
   razem jesteś już zalogowany.
2. Kliknij na stronie przycisk wybierania plików. Okienko wybierania plików się
   nie otwiera – książki dodają się same.
3. Kliknij na stronie przycisk wysyłania.

Kopie książek są usuwane po zamknięciu okna. Jeśli calibre nie ma wbudowanej przeglądarki (niektóre pakiety calibre
w Linuksie), strona otwiera się w Twojej przeglądarce, a obok folder
z książkami; przeciągnij książki na stronę. Ten folder jest usuwany po
zamknięciu calibre.

#### Czy to bezpieczne?
* **Hasło trafia tylko do Amazona.** W oknie jest zwykła strona Amazona,
  połączona tak samo bezpiecznie jak w przeglądarce. Wtyczka nie czyta hasła
  ani niczego, co wpisujesz na stronie, i sama niczego nie wysyła – wysyłasz Ty,
  przyciskiem na stronie. Kod wtyczki jest otwarty, więc każdy może to
  sprawdzić.
* **Widać, gdzie jesteś.** U góry okna zawsze jest adres strony. Kłódka
  i napis „Bezpieczne połączenie” oznaczają bezpieczne połączenie ze stroną
  Amazona. W innym wypadku adres jest czerwony, z ostrzeżeniem – wtedy się nie
  loguj.
* **Tylko strony Amazona.** Linki prowadzące poza Amazona otwierają się w Twojej
  przeglądarce, nie w tym oknie. Książki dostaje tylko strona Amazona.
* **Wyślij przez moją przeglądarkę…** – dla tych, którzy nie chcą logować się
  w tym oknie: otwiera stronę Send to Kindle w Twojej przeglądarce, a obok
  folder z książkami; przeciągnij książki na stronę. Folder jest usuwany po
  zamknięciu calibre.
* **Usuń zapamiętane logowanie** – okno zapamiętuje logowanie do Amazona, żeby
  następnym razem nie trzeba było logować się od nowa; ten przycisk usuwa je
  z komputera. Logowanie jest zapisane w folderze konfiguracji calibre,
  w podfolderze `plugins/epubQTools Send to Kindle` (folder konfiguracji calibre to zwykle
  `~/.config/calibre` w Linuksie, `%APPDATA%\calibre` w Windows,
  `~/Library/Preferences/calibre` w macOS). Kto ma dostęp do tego folderu, na
  przykład przez kopię zapasową albo synchronizację, może z tego logowania
  skorzystać. Jeśli to Cię niepokoi, po wysłaniu kliknij
  **Usuń zapamiętane logowanie**.

#### Albo e-mailem z calibre
Poprawione książki można też wysłać wbudowaną w calibre wysyłką e-mailem, na
adres Send to Kindle Twojego czytnika (kończy się na `@kindle.com`) – bez
logowania do Amazona w calibre. Poprawiony EPUB zastępuje w bibliotece
oryginał, więc wysyłana jest poprawiona książka.

1. W calibre: **Ustawienia → Udostępnianie książek poprzez email**. Ustaw
   wysyłanie poczty (calibre podpowiada ustawienia popularnych skrzynek), dodaj
   adres Kindle'a i w kolumnie **Formaty** wpisz `EPUB` – inaczej calibre może
   wysłać inny format książki albo zamienić ją na inny.
2. Na koncie Amazona dodaj adres, z którego calibre wysyła pocztę, do
   zatwierdzonych adresów dokumentów osobistych (*Zarządzaj zawartością
   i urządzeniami → Preferencje → Ustawienia dokumentów osobistych*).
3. Zaznacz książki i kliknij **Połącz/udostępnij → Prześlij mailem do …**.

Każda książka idzie osobnym e-mailem. Przy Gmailu, Outlooku i GMX calibre
czeka około 5 minut przed każdym kolejnym e-mailem, żeby poczta nie uznała go
za spam, więc 10 książek wysyła się około 45 minut. Tę przerwę zmienia
ustawienie `public_smtp_relay_delay` w **Ustawienia → Parametry**.

**Uwaga:** calibre zapisuje hasło do poczty w swoim folderze konfiguracji
(plik `smtp.py`) bez szyfrowania – kto ma dostęp do tego folderu, odczyta je.
Najlepiej załóż do tego osobną skrzynkę, używaną tylko do wysyłania książek
na Kindle'a, a nie swoją główną pocztę.

### Format KFX (wtyczka KFX Output)
Książkę można też wgrać na Kindle'a jako plik KFX przez kabel USB, bez Send to
Kindle. Służy do tego wtyczka [KFX Output](https://www.mobileread.com/forums/showthread.php?t=272407)
(autor: John Howell) razem z programem
[Kindle Previewer](https://kdp.amazon.com/help/topic/G202131170) Amazona, który
działa na Windows i macOS (na Linuksie – zob. [niżej](#kfx-na-linuksie)).

Na najnowszych czytnikach (np. Kindle Paperwhite z 2026 roku) KFX jest lepszym
wyborem niż AZW3. W pliku AZW3 wgranym przez kabel przypisy nie otwierają się
w okienku, nie ma okładki, a pozycja menu **Okładka** nie działa – tak samo
w pliku AZW3 z calibre, jak i w pobranym ze strony Send to Kindle. Na starszych
czytnikach (np. Kindle Voyage) AZW3 działa poprawnie.

Zwykła konwersja w calibre do KFX daje jednak książkę
**bez dzielenia wyrazów**: calibre przy konwersji usuwa z tekstu miękkie
łączniki, a KFX Output zostawia w tekście polski język, w którym Kindle nie
dzieli wyrazów (zob. [wyżej](#kindle-książka-po-angielsku-a-wyrazy-dzielone-po-polsku)).

Dlatego wtyczka epubQTools ma ustawienie **Zrób też KFX**. Gdy jest włączone,
po poprawieniu książki:
1. Z poprawionego EPUB powstaje kopia dla KFX Output. Jeśli dzielenie jest
   włączone, a Kindle nie dzieli wyrazów w języku książki (np. po polsku), tekst
   w kopii jest oznaczony jako angielski (`<body lang="en">`). Język w opisie
   książki (`dc:language`) zostaje, więc Kindle używa słownika i Wikipedii
   w języku książki, a wyrazy dzieli w miejscach wstawionych przez epubQTools.
   Książki w językach, które Kindle zna (np. angielskim, niemieckim), nie są
   zmieniane.
2. KFX Output robi z tej kopii plik KFX bezpośrednio, bez konwersji calibre
   (jak `calibre-debug -r "KFX Output" -- książka.epub`), jako dokument osobisty
   (PDOC).
3. Plik KFX zastępuje format KFX książki w calibre, a wtyczka wpisuje do niego
   tytuł, autorów i okładkę z biblioteki calibre. EPUB w bibliotece zostaje
   taki, jak po poprawieniu (bez angielskiego oznaczenia).

Kindle Previewer potrzebuje około minuty lub więcej na jedną książkę. Gdy KFX
nie powstanie (np. przez błąd KFX Output), poprawiony EPUB i tak jest
zapisany, a okienko z wynikiem pokazuje książki bez KFX; przyczyna jest
w **Pokaż szczegóły**. Bez programu Kindle Previewer okienko mówi o tym raz
i wtyczka nie próbuje robić KFX dla pozostałych książek. Bez wtyczki KFX Output
książki są poprawiane bez KFX.

Gotowy plik KFX skopiuj na Kindle'a przez kabel USB (folder `documents`).
Nie konwertuj takiej książki do KFX zwykłą konwersją calibre – straci podział
wyrazów.

### KFX na Linuksie
Kindle Previewer nie ma wersji dla Linuksa. Jego wersja dla Windows może działać
pod Wine w kontenerze (podman), a wszystko to przygotowuje skrypt
`prepare-kindle-previewer.sh`. Potem **Zrób też KFX** działa tak samo jak na
Windows i macOS. To jest zrobione tylko dla wtyczki epubQTools: zwykła
konwersja calibre do KFX z tego nie korzysta.

Potrzebne są:
- komputer z 64-bitowym procesorem Intel albo AMD (nie ARM, np. nie Raspberry
  Pi), co najmniej 4 GB pamięci i około 6 GB wolnego miejsca na dysku;
- podman (Fedora: `sudo dnf install podman`, Debian i Ubuntu:
  `sudo apt install podman`);
- calibre ze strony calibre albo z pakietów dystrybucji (calibre zainstalowane
  jako Flatpak albo Snap nie może uruchomić podmana), z wtyczką KFX Output.

Jak to zrobić:
1. Pobierz Kindle Previewer **dla Windows** ze
   [strony Amazona](https://kdp.amazon.com/help/topic/G202131170) (plik
   `KindlePreviewerSetup.exe`) do katalogu Pobrane.
2. Pobierz skrypt [prepare-kindle-previewer.sh](https://github.com/quiris11/epubQTools/releases/latest/download/prepare-kindle-previewer.sh).
3. Uruchom go w terminalu: `bash ~/Pobrane/prepare-kindle-previewer.sh`
4. Poczekaj na „Gotowe” – za pierwszym razem około 10 minut, głównie na
   pobieranie Wine. Na końcu skrypt konwertuje małą próbną książkę, więc
   „Gotowe” znaczy, że Kindle Previewer działa.
5. W calibre włącz w ustawieniach epubQTools **Zrób też KFX**.

Skrypt nie potrzebuje hasła administratora i niczego nie instaluje w systemie:
robi obraz kontenera z Wine (około 2,6 GB), rozpakowuje Kindle Previewer do
`~/.local/share/epubQTools/kindle-previewer` (około 0,9 GB) i trzyma ustawienia
Wine w wolumenie podmana (około 1,6 GB). Instalator Kindle Previewer nie jest
potem potrzebny. `bash prepare-kindle-previewer.sh --remove` usuwa wszystko,
co zrobił.

Żeby zaktualizować Kindle Previewer, pobierz nowy instalator do katalogu
Pobrane i uruchom skrypt jeszcze raz (około minuty). Jeśli nowa wersja nie
przejdzie próbnej konwersji, skrypt przywraca poprzednią, więc KFX dalej
działa. Nowy Kindle Previewer może potrzebować nowszego Wine – wtedy uruchom
`bash prepare-kindle-previewer.sh --update-wine` (kilka minut; działa też bez
instalatora).

Sprawdzone na Fedorze 45 (podman 6.2, Kindle Previewer 4.0.6). Inne
dystrybucje powinny działać tak samo, bo Wine i Kindle Previewer działają
w kontenerze, ale nie były próbowane. Jeśli podman nie działa dla zwykłego
użytkownika (np. na Ubuntu 24.04 i nowszym), skrypt o tym powie; zwykle pomaga
doinstalowanie `uidmap` (`sudo apt install uidmap`).

### Ustawienia
| Ustawienie | Domyślnie | Co robi |
|---|---|---|
| Dziel wyrazy | tak | Dzieli wyrazy w języku książki. Wyłączone: epubQTools nie dzieli wyrazów. |
| Najkrótszy kawałek dzielonego wyrazu | 2 litery, 2 litery | Ile liter co najmniej zostaje *na końcu wiersza* przed łącznikiem i ile przechodzi *na początek następnego wiersza*, od 2 do 5. Zob. [Dzielenie wyrazów](#dzielenie-wyrazów). Działa tylko z „Dziel wyrazy”. |
| Dołącz reset CSS | nie | Dodaje do każdej strony książki mały plik stylów: te same małe marginesy (5 pt) wokół tekstu, akapity bez lewego i prawego marginesu i w zwykłej wielkości, jeden font w całym tekście. Przydaje się, gdy książka wygląda inaczej w każdym czytniku. Bez tego książka zachowuje swój wygląd. |
| Wyrównanie tekstu | Wyjustuj tekst wyrównany do lewej | *Wyjustuj tekst wyrównany do lewej*: tekst dostaje równy prawy brzeg. *Wyrównaj do lewej tekst wyjustowany*: odwrotnie, prawy brzeg jest nierówny. *Bez zmian*: wyrównanie zostaje takie jak w książce. |
| Usuń kolory | nie | Usuwa kolory tekstu i tła, żeby książka wyglądała tak samo na czytnikach czarno-białych i w trybie nocnym. Działa tylko wtedy, gdy wyrównanie nie jest „Bez zmian”. |
| Margines lewy i prawy | nie | Dodaje z lewej i prawej strony margines podanej szerokości (w pikselach). Działa tylko z „Dołącz reset CSS”. |
| Usuń wbudowane fonty | nie | Usuwa fonty książki; czytnik używa własnego fontu. |
| Dodaj przybliżoną listę stron (w książkach bez niej) | tak | Dodaje numery stron (jedna strona = mniej więcej tyle samo tekstu), więc czytnik może pokazywać numery stron. Książki z własną listą stron nie są zmieniane. |
| Liczba stron z opisu LubimyCzytać | nie | Gdy opis książki ma liczbę stron książki papierowej dopisaną przez wtyczkę pobierania danych [LubimyCzytać](https://lubimyczytac.pl) (jej opcja *Number of pages*: „Książka ma 152 strony.” albo „Liczba stron w książce: 152”), lista stron ma dokładnie tyle stron; tę liczbę pokazują kolumna *Strony* w calibre i czytnik. Strony nadal są przybliżone, tylko ich liczba zgadza się z książką papierową. Gdy liczba nie pasuje do tekstu (np. dotyczy innego wydania), dodawane są zwykłe strony. Działa tylko z listą stron. |
| Zrób też KFX (wymaga wtyczki KFX Output i programu Kindle Previewer) | nie | Po poprawieniu robi format KFX z dzieleniem wyrazów działającym na Kindle. Zob. [Format KFX](#format-kfx-wtyczka-kfx-output). |
| Strona Amazona | amazon.com | Strona Amazona Twojego konta, na której **Przekaż do Send to Kindle…** otwiera stronę Send to Kindle. |
| Sprawdzaj nową wersję wtyczki na GitHubie (raz dziennie) | tak | Zob. [Nowe wersje](#nowe-wersje). Wyłączone: wtyczka nie pyta GitHuba. |

**Przywróć domyślne** w okienku ustawień przywraca wartości z tabeli, oprócz
strony Amazona i sprawdzania nowych wersji.

## Wiersz poleceń (terminal)

### Instalacja
1. Zainstaluj Pythona 3 (https://www.python.org).
2. Pobierz „Source code (zip)” z
   [najnowszego wydania](https://github.com/quiris11/epubQTools/releases/latest)
   i rozpakuj go, np. do katalogu `epubQTools-1.6`.
3. Zainstaluj potrzebne biblioteki (w Windows zamiast `python3` wpisuj `py`, tu
   i niżej):
   ```
   python3 -m pip install lxml css-parser tinycss2 cssselect
   ```

### Używanie
Na końcu polecenia podajesz katalog z książkami (razem z podkatalogami):
```
python3 epubQTools-1.6 -e ~/Książki      # popraw wszystkie książki; poprawione trafią do ~/Książki/MOH
python3 epubQTools-1.6 -i -e ~/Książki   # wybierz z listy, które książki poprawić
python3 epubQTools-1.6 -e -j ~/Książki   # popraw wszystkie książki, kilka naraz (szybciej)
python3 epubQTools-1.6 -q ~/Książki      # sprawdź książki i wypisz ich problemy
```
Książki już poprawione są pomijane (`-f` poprawia je ponownie).

Opcje można łączyć, np. `-n -e -t` zmienia nazwy oryginałów, poprawia je
i przygotowuje do Send to Kindle. `-h` pokazuje krótko wszystkie opcje
(po angielsku).

#### Co zrobić
| Opcja | Co robi |
|---|---|
| `-e` | Poprawia książki i dzieli wyrazy. Poprawiona kopia `Nazwa_moh.epub` trafia do katalogu `MOH` w katalogu z książkami (książki z podkatalogów dostają te same podkatalogi w `MOH`). Oryginał się nie zmienia. |
| `-q` | Sprawdza książki i wypisuje ich problemy: błędy w plikach i stylach, problemy z okładką, brak autora, tytułu albo języka, fonty, których czytnik nie odczyta… Niczego nie zmienia. |
| `-p` | Sprawdza książki programem EpubCheck, oficjalnym programem do sprawdzania EPUB (zob. [Dodatkowe narzędzia](#dodatkowe-narzędzia-nieobowiązkowe)). Niczego nie zmienia. |
| `-k` | Zamienia poprawione książki na pliki MOBI dla starszych Kindle, programem kindlegen (zob. [Dodatkowe narzędzia](#dodatkowe-narzędzia-nieobowiązkowe)). Plik MOBI trafia obok poprawionej książki. |
| `-n` | Zmienia nazwy **oryginalnych** plików na „Autor - Tytuł.epub”, według autora i tytułu zapisanych w książce. Jeśli taki plik już jest, dodaje „ (1)”. Najpierw naprawia plik tak samo jak `--fix-missing-container` (np. `kindlegensrc.epub` wyjęty z pliku MOBI). |
| `-t` | Kopiuje poprawione książki do katalogu `TS2K` jako „Tytuł.epub” (bez autora i bez `_moh`), gotowe do wysłania przez Send to Kindle. Potrzebuje nazw „Autor - Tytuł”, więc używaj go z `-n`. Katalog jest najpierw opróżniany (z `-i` podmieniane są tylko wybrane książki). |
| `--author "Nazwisko, Imię"` | Zmienia autora zapisanego w **oryginalnej** książce. Tylko z `-i` i dla jednej książki. |
| `--title "Tytuł"` | Zmienia tytuł zapisany w **oryginalnej** książce. Tylko z `-i` i dla jednej książki. |

#### Które książki
| Opcja | Co robi |
|---|---|
| `-i` | Pokazuje listę książek do wyboru. Z numerami bierze książki o tych numerach z listy: `-i 3`, `-i 1,3,5-7`. |
| `-m` | Z `-q` albo `-p`: sprawdza poprawione książki (`_moh.epub`) zamiast oryginałów. |
| `-f` | Poprawia (`-e`) albo zamienia (`-k`) ponownie książki zrobione wcześniej, zastępując poprzednie wyniki. |

#### Szybciej
| Opcja | Co robi |
|---|---|
| `-j [N]` | Z `-e` albo `-p`: pracuje na N książkach naraz, co jest szybsze na komputerze z kilkoma procesorami. Bez N: tyle książek naraz, ile komputer ma procesorów (ile – pokazuje `-h`). Komunikaty są takie same i w tej samej kolejności jak bez `-j`. Pozostałe kroki (`-n`, `-t`, `-k`, `-q`) idą jak dotąd po jednej książce. Każda książka robiona naraz zajmuje osobno pamięć (z `-p` także osobną Javę), więc gdy komputer zwalnia, podaj mniejsze N, np. `-j 4`. |

#### Jak poprawiać (z `-e`)
W terminalu reset CSS jest włączony; `-c` daje ten sam wynik co wtyczka
z ustawieniami domyślnymi. Dokładniejszy opis każdej opcji jest
w [ustawieniach wtyczki](#ustawienia).

| Opcja | Co robi |
|---|---|
| `-s` | Nie dzieli wyrazów. |
| `--hyphen-min L/R` | Najkrótszy kawałek dzielonego wyrazu: L liter na końcu wiersza, R liter na początku następnego, od 2 do 5 (domyślnie `2/2`), np. `--hyphen-min 2/3`. Nie działa z `-s`. |
| `-c` | Nie dodaje resetu CSS (książka zachowuje swój wygląd). |
| `--skip-justify` | Zostawia wyrównanie tekstu takie jak w książce (zwykle tekst wyrównany do lewej jest justowany). |
| `--left` | Wyrównuje do lewej tekst wyjustowany (wersja próbna). |
| `--remove-colors` | Usuwa kolory tekstu i tła. Nie działa z `--skip-justify`. |
| `--remove-fonts` | Usuwa fonty książki; czytnik używa własnego fontu. |
| `--book-margin LICZBA` | Dodaje lewy i prawy margines szerokości LICZBA pikseli. Nie działa z `-c`. |
| `--skip-page-list` | Nie dodaje przybliżonych numerów stron. |
| `--fix-missing-container` | Naprawia książkę, która się nie otwiera, bo brakuje pliku wskazującego, gdzie jest treść (`container.xml`), albo zły jest wpis o rodzaju pliku (`mimetype`). Zmienia **oryginalny** plik. `-n` robi to samo przy zmianie nazwy. |

#### Co zgłaszać (z `-q`)
| Opcja | Co robi |
|---|---|
| `-u` | Zgłasza tylko błędy stylów, bez ostrzeżeń (rzeczy, które sprawiają kłopot tylko w niektórych czytnikach). |
| `-w` | Nie zgłasza fontów zapisanych z nietypowym rodzajem pliku. |
| `--list-fonts` | Wypisuje wszystkie fonty każdej książki. |
| `-a` | Wypisuje każdy problem w jednej linii zaczynającej się od nazwy pliku (łatwo sortować i przeszukiwać). |

#### Komunikaty i narzędzia
| Opcja | Co robi |
|---|---|
| `-v` | Pokazuje wszystkie komunikaty, także o każdej zmianie. Zwykle pokazywane są tylko problemy. |
| `-l [KATALOG]` | Zapisuje wszystkie komunikaty do pliku `eQT-DATA.log`, w podanym katalogu albo w katalogu z książkami. |
| `--tools KATALOG` | Gdzie szukać EpubCheck i kindlegen (zob. niżej). |
| `-d` | Z `-k`: mniejsze pliki MOBI, ale wolniejsza zamiana. |
| `-V` | Pokazuje wersję epubQTools. |
| `-h` | Pokazuje krótko wszystkie opcje (po angielsku). |

W terminalu komunikaty mają kolory: czerwone to błędy, żółte – ostrzeżenia,
szare – ostrzeżenia o stylach (jest ich zwykle dużo i są mniej ważne, więc nie
zasłaniają pozostałych), zielone – to, co się udało. Plik z `-l` jest bez
kolorów. Kolory wyłącza zmienna środowiskowa `NO_COLOR`.

### Dodatkowe narzędzia (nieobowiązkowe)
* **EpubCheck** (`-p`) – oficjalny program do sprawdzania EPUB, wymaga Javy.
  Jego plik zip (nierozpakowany) umieść w katalogu narzędzi. Komunikaty już
  przeanalizowane i uznane za nieszkodliwe (najczęściej błędy w pliku wydawcy,
  które czytnikom nie przeszkadzają) są żółte zamiast czerwonych i mają pod
  spodem krótkie wyjaśnienie (`= known: ...`), a podsumowanie książki mówi,
  czy wszystkie jej komunikaty są znane. Lista jest w
  [lib/resources/epubcheck_known.txt](lib/resources/epubcheck_known.txt) –
  jeśli uważasz, że któreś wyjaśnienie jest błędne, zgłoś to (issue).
* **kindlegen** (`-k`) – zamienia poprawione książki na MOBI dla starszych
  Kindle. Sam program umieść w katalogu narzędzi (jest też znajdowany, gdy jest
  zainstalowany w systemie).

Katalog narzędzi to `~/.local/share/epubQTools/` w Linuksie i macOS oraz
`%LOCALAPPDATA%\epubQTools\` w Windows (inny: `--tools KATALOG`).

## Na blogu
- [Przypisy w dymkach na Kindle: pięć zasad, które poznałem po miesiącu prób](https://blog.blaut.biz/2026/12/przypisy-w-dymkach-na-kindle-piec-zasad-ktore-poznalem-po-miesiacu-prob.html)
- [Skąd się biorą numery stron w książkach wysłanych na Kindle – i jak je dodać tam, gdzie ich nie ma](https://blog.blaut.biz/2026/10/skad-sie-biora-numery-stron-w-ksiazkach-wyslanych-na-kindle-i-jak-je-dodac-tam-gdzie-ich-nie-ma.html)
- [Po wpisie o epubQTools 1.3: dlaczego AZW3 wgrany kablem stracił dymki i okładkę](https://blog.blaut.biz/2026/12/po-wpisie-o-epubqtools-1-3-dlaczego-azw3-wgrany-kablem-stracil-dymki-i-okladke.html)
- Wpisy o kolejnych wersjach: [1.0](https://blog.blaut.biz/2026/11/epubqtools-1-0-poprawianie-e-bookow-teraz-takze-jednym-kliknieciem-w-calibre.html) · [1.1](https://blog.blaut.biz/2026/11/epubqtools-1-1-polskie-e-booki-bez-dziur-miedzy-slowami-takze-na-nowszych-kindle.html) · [1.2](https://blog.blaut.biz/2026/11/epubqtools-1-2-send-to-kindle-we-wtyczce-strony-jak-w-ksiazce-papierowej.html) · [1.2.1](https://blog.blaut.biz/2026/12/epubqtools-1-2-1-poprawka-dzielenia-wyrazow-na-nowszych-kindle.html) · [1.3](https://blog.blaut.biz/2026/12/epubqtools-1-3-kfx-z-dzielenie-wyrazow-zamiast-okrojonego-azw3-na-najnowszych-kindle.html) · [1.4](https://blog.blaut.biz/2026/12/epubqtools-1-4-wiecej-o-dzieleniu-wyrazow-cofanie-poprawki-i-kfx-na-linuksie.html) · [1.5](https://blog.blaut.biz/2026/12/epubqtools-1-5-dedykacje-i-tytuly-rozdzialow-bez-podzielonych-wyrazow.html) · [1.6](https://blog.blaut.biz/2026/12/epubqtools-1-6-wyrazy-dzielone-tak-jak-lubisz.html)

## Licencja
epubQTools to wolne oprogramowanie na licencji GNU Affero General Public
License w wersji 3 lub nowszej (plik [LICENSE](LICENSE)): każdy może go
używać, czytać i zmieniać kod oraz przekazywać go dalej, także po zmianach –
pod warunkiem, że razem z kodem i na tej samej licencji. Kilka części pochodzi
od innych autorów i ma własne licencje (GPL 3, LGPL, BSD): kod z calibre,
dzielenie wyrazów i polski słownik podziału, tinycss2 i cssselect we wtyczce
do calibre.
Ich lista jest w pliku [NOTICE](NOTICE), a teksty licencji w katalogu
[licenses/](licenses/).
