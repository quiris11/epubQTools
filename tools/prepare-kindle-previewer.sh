#!/usr/bin/env bash
#
# This file is part of epubQTools, licensed under GNU Affero GPLv3 or later.
# Copyright © Robert Błaut. See NOTICE for more information.
#
# Kindle Previewer setup script for Linux (Intel/AMD 64-bit).
#
# Prepares Amazon's Kindle Previewer (the Windows version) to run under Wine
# in a podman container, so that the "Make also KFX" setting of the
# epubQTools calibre plugin works on Linux. Nothing is installed in the
# system: the container image, a podman volume with the Wine settings and
# the folder ~/.local/share/epubQTools/kindle-previewer are all.
#
# Usage:
#   bash prepare-kindle-previewer.sh [KindlePreviewerSetup.exe]
#   bash prepare-kindle-previewer.sh --update-wine [KindlePreviewerSetup.exe]
#   bash prepare-kindle-previewer.sh --remove
#
# Without a file name the installer is looked for in the Downloads folder;
# when there is none, an already prepared Kindle Previewer is kept.
# Run it again after downloading a new Kindle Previewer. When an update
# fails, the previous version is brought back.

set -euo pipefail

SCRIPT_VERSION=1
IMAGE=localhost/epubqtools-kindle-previewer:$SCRIPT_VERSION
BASE_IMAGE=docker.io/library/fedora:45
VOLUME=epubqtools-kindle-previewer-wine
DATA=$HOME/.local/share/epubQTools/kindle-previewer
PREVIEWER_PAGE=https://kdp.amazon.com/help/topic/G202131170
NEED_DISK_GB=6
NEED_MEMORY_GB=4
PODMAN_HINT_PL="Na Ubuntu 24.04 i nowszym zwykle pomaga: sudo apt install podman uidmap; więcej w README epubQTools (rozdział o KFX na Linuksie)."
PODMAN_HINT_EN="On Ubuntu 24.04 and newer this usually helps: sudo apt install podman uidmap; more in the epubQTools README (the part about KFX on Linux)."

case "${LC_ALL:-${LC_MESSAGES:-${LANG:-}}}" in
    pl*) PL=1 ;;
    *) PL= ;;
esac

# say "Polish text" "English text"
say() { if [ -n "$PL" ]; then printf '%s\n' "$1"; else printf '%s\n' "$2"; fi; }
step() { printf '\n'; say "== $1" "== $2"; }
warn() { say "UWAGA: $1" "WARNING: $2" >&2; }
fail() { printf '\n' >&2; say "BŁĄD: $1" "ERROR: $2" >&2; exit 1; }

usage() {
    say "Przygotowuje Kindle Previewer (wersję dla Windows) do pracy pod Wine
w kontenerze podmana, żeby we wtyczce epubQTools działało „Zrób też KFX”.

Użycie:
  bash $0 [KindlePreviewerSetup.exe]   przygotuj (albo zaktualizuj)
  bash $0 --update-wine [plik]         to samo, a do tego pobierz najnowsze Wine
  bash $0 --remove                     usuń wszystko, co skrypt przygotował

Bez nazwy pliku instalator jest szukany w katalogu Pobrane; gdy go nie ma,
zostaje już przygotowany Kindle Previewer. Gdy aktualizacja się nie uda,
wraca poprzednia wersja.
Instalator: $PREVIEWER_PAGE (wersja dla Windows)." \
"Prepares Kindle Previewer (the Windows version) to run under Wine in a
podman container, so that \"Make also KFX\" works in the epubQTools plugin.

Usage:
  bash $0 [KindlePreviewerSetup.exe]   prepare (or update)
  bash $0 --update-wine [file]         the same, and get the newest Wine too
  bash $0 --remove                     remove everything the script prepared

Without a file name the installer is looked for in the Downloads folder;
when there is none, an already prepared Kindle Previewer is kept. When an
update fails, the previous version is brought back.
Installer: $PREVIEWER_PAGE (the Windows version)."
}

# images of this script with another tag: left by an earlier version of the
# script, which used other images
other_images() {
    podman images --format '{{.Repository}}:{{.Tag}}' "${IMAGE%:*}" 2>/dev/null |
        grep -vxF -e "$IMAGE" -e "${IMAGE%:*}:<none>" || true
}

podman_run() {
    podman run --rm --userns=keep-id --security-opt label=disable "$@"
}

remove_all() {
    say "Usuwam obraz $IMAGE, wolumen $VOLUME i katalog $DATA." \
        "Removing the image $IMAGE, the volume $VOLUME and the folder $DATA."
    if command -v podman >/dev/null; then
        local old
        for old in "$IMAGE" $(other_images); do
            podman image rm -f "$old" >/dev/null 2>&1 || true
        done
        podman volume rm -f "$VOLUME" >/dev/null 2>&1 || true
    fi
    rm -rf -- "$DATA"
    rmdir -- "$HOME/.local/share/epubQTools" 2>/dev/null || true
    say "Gotowe." "Done."
}

check_system() {
    step "Sprawdzam komputer" "Checking the computer"
    [ "$(uname -s)" = Linux ] ||
        fail "ten skrypt jest tylko dla Linuksa." "this script is only for Linux."
    [ "$(uname -m)" = x86_64 ] ||
        fail "Kindle Previewer pod Wine działa tylko na procesorach Intel/AMD 64-bit (x86_64), a ten komputer ma $(uname -m)." \
             "Kindle Previewer under Wine works only on Intel/AMD 64-bit processors (x86_64); this computer has $(uname -m)."
    if ! command -v podman >/dev/null; then
        fail "brak programu podman. Zainstaluj go, np.:
  Fedora:          sudo dnf install podman
  Debian, Ubuntu:  sudo apt install podman
  Arch:            sudo pacman -S podman
  openSUSE:        sudo zypper install podman
i uruchom ten skrypt jeszcze raz." \
             "podman is missing. Install it, e.g.:
  Fedora:          sudo dnf install podman
  Debian, Ubuntu:  sudo apt install podman
  Arch:            sudo pacman -S podman
  openSUSE:        sudo zypper install podman
and run this script again."
    fi
    local version major
    version=$(podman version --format '{{.Client.Version}}' 2>/dev/null || echo 0)
    major=${version%%.*}
    [ "${major:-0}" -ge 4 ] 2>/dev/null ||
        fail "podman $version jest za stary (potrzebny 4 albo nowszy)." \
             "podman $version is too old (4 or newer is needed)."
    local out
    if ! out=$(podman info 2>&1 >/dev/null); then
        printf '%s\n' "$out" | tail -5 >&2
        fail "podman nie działa dla zwykłego użytkownika (komunikat wyżej). $PODMAN_HINT_PL" \
             "podman does not work for a normal user (message above). $PODMAN_HINT_EN"
    fi

    local store free_kb
    store=$(podman info --format '{{.Store.GraphRoot}}' 2>/dev/null || echo "$HOME")
    mkdir -p "$store" 2>/dev/null || store=$HOME
    for dir in "$HOME" "$store"; do
        free_kb=$(df -Pk "$dir" | awk 'NR==2 {print $4}')
        if [ "${free_kb:-0}" -lt $((NEED_DISK_GB * 1024 * 1024)) ]; then
            fail "za mało miejsca w $dir: wolne $((free_kb / 1024 / 1024)) GB, potrzebne ok. $NEED_DISK_GB GB." \
                 "not enough space in $dir: $((free_kb / 1024 / 1024)) GB free, about $NEED_DISK_GB GB needed."
        fi
    done

    local mem_kb
    mem_kb=$(awk '/^MemTotal:/ {print $2}' /proc/meminfo)
    if [ "${mem_kb:-0}" -lt $((NEED_MEMORY_GB * 1000 * 1000)) ]; then
        warn "komputer ma mniej niż $NEED_MEMORY_GB GB pamięci – Kindle Previewer może nie dać rady." \
             "the computer has less than $NEED_MEMORY_GB GB of memory - Kindle Previewer may fail."
    fi

    if command -v flatpak >/dev/null &&
       flatpak info com.calibre_ebook.calibre >/dev/null 2>&1; then
        warn "calibre jest zainstalowane też jako Flatpak. Calibre z Flatpaka nie może uruchomić podmana – KFX zrobi tylko calibre z instalatora ze strony calibre albo z pakietów dystrybucji." \
             "calibre is also installed as a Flatpak. calibre from Flatpak cannot start podman - only calibre from the calibre website installer or from the distribution packages can make KFX."
    fi
    if command -v snap >/dev/null && snap list calibre >/dev/null 2>&1; then
        warn "calibre jest zainstalowane też jako Snap. Calibre ze Snapa nie może uruchomić podmana – KFX zrobi tylko calibre z instalatora ze strony calibre albo z pakietów dystrybucji." \
             "calibre is also installed as a Snap. calibre from Snap cannot start podman - only calibre from the calibre website installer or from the distribution packages can make KFX."
    fi
    say "podman $version – w porządku." "podman $version - OK."
}

find_installer() {
    local given=${1:-}
    if [ -n "$given" ]; then
        [ -f "$given" ] || fail "nie ma pliku $given." "there is no file $given."
        INSTALLER=$(realpath -- "$given")
        return
    fi
    local dirs=("$HOME/Downloads" "$HOME/Pobrane")
    if command -v xdg-user-dir >/dev/null; then
        dirs+=("$(xdg-user-dir DOWNLOAD 2>/dev/null || true)")
    fi
    INSTALLER=$(for d in "${dirs[@]}"; do
                    [ -n "$d" ] && [ -d "$d" ] &&
                        find "$d" -maxdepth 1 -type f -iname 'KindlePreviewerSetup*.exe' -printf '%T@ %p\n'
                done 2>/dev/null | sort -nr | head -1 | cut -d' ' -f2- || true)
    if [ -z "$INSTALLER" ] && [ -f "$DATA/app/KindlePreviewerCLI.exe" ]; then
        return
    fi
    if [ -z "$INSTALLER" ]; then
        fail "nie znalazłem instalatora Kindle Previewer (KindlePreviewerSetup.exe) w katalogu Pobrane.
Pobierz wersję dla Windows ze strony $PREVIEWER_PAGE
i uruchom skrypt jeszcze raz (albo podaj ścieżkę: bash $0 <plik>)." \
             "the Kindle Previewer installer (KindlePreviewerSetup.exe) was not found in the Downloads folder.
Download the Windows version from $PREVIEWER_PAGE
and run the script again (or give the path: bash $0 <file>)."
    fi
}

image_id() { podman image inspect --format '{{.Id}}' "$1" 2>/dev/null || true; }
wine_version() { podman_run "$IMAGE" wine64 --version 2>/dev/null || true; }

build_image() {
    step "Obraz kontenera z Wine (pierwszy raz kilka minut, ok. 2,6 GB)" \
         "Container image with Wine (the first time a few minutes, about 2.6 GB)"
    local build=()
    if podman image exists "$IMAGE"; then
        if [ -z "$UPDATE_WINE" ]; then
            say "Już jest: $IMAGE" "Already there: $IMAGE"
            return
        fi
        # the old image is kept until the test conversion passes
        OLD_IMAGE_ID=$(image_id "$IMAGE")
        OLD_BASE_ID=$(image_id "$BASE_IMAGE")
        OLD_WINE=$(wine_version)
        build=(--pull=always --no-cache)
    fi
    local ctx
    ctx=$(mktemp -d)
    printf 'FROM %s\n' "$BASE_IMAGE" > "$ctx/Containerfile"
    cat >> "$ctx/Containerfile" <<'EOF'
RUN dnf -y install --setopt=install_weak_deps=False wine-core wine-common 7zip \
 && dnf clean all && rm -rf /var/cache/dnf /var/log/dnf*
ENV WINEDEBUG=-all WINEPREFIX=/wine
RUN useradd -m kpr && mkdir /wine && chown kpr /wine
USER kpr
EOF
    if ! podman build "${build[@]}" -t "$IMAGE" "$ctx"; then
        rm -rf -- "$ctx"
        fail "nie udało się zbudować obrazu (komunikaty wyżej). Sprawdź połączenie z internetem i uruchom skrypt jeszcze raz. $PODMAN_HINT_PL" \
             "the image could not be built (messages above). Check the internet connection and run the script again. $PODMAN_HINT_EN"
    fi
    rm -rf -- "$ctx"
    if [ -n "$OLD_IMAGE_ID" ]; then
        local new
        new=$(wine_version)
        if [ "$new" = "$OLD_WINE" ]; then
            say "Nowszego Wine nie ma: ${new:-?}." "There is no newer Wine: ${new:-?}."
        else
            WINE_CHANGED=1
            say "Wine: ${OLD_WINE:-?} → ${new:-?}" "Wine: ${OLD_WINE:-?} -> ${new:-?}"
        fi
    fi
}

unpack_previewer() {
    step "Rozpakowuję Kindle Previewer (1–2 minuty, ok. 0,9 GB)" \
         "Unpacking Kindle Previewer (1-2 minutes, about 0.9 GB)"
    say "Instalator: $INSTALLER" "Installer: $INSTALLER"
    mkdir -p "$DATA"
    rm -rf -- "$DATA/app.new" "$DATA/app.old"
    mkdir "$DATA/app.new"
    if ! podman_run -v "$INSTALLER:/in/setup.exe:ro" -v "$DATA/app.new:/out" "$IMAGE" sh -c '
            set -e
            cd /tmp
            7z x -y -oinst /in/setup.exe >/dev/null
            msix=$(find inst -iname "KindlePreviewerApp*.msix" | head -1)
            [ -n "$msix" ] || { echo "no KindlePreviewerApp.msix in the installer" >&2; exit 1; }
            7z x -y -o/out "$msix" >/dev/null'; then
        rm -rf -- "$DATA/app.new"
        fail "nie udało się rozpakować instalatora. Czy to na pewno instalator Kindle Previewer dla Windows?" \
             "the installer could not be unpacked. Is it the Kindle Previewer installer for Windows?"
    fi
    local cli dir
    cli=$(find "$DATA/app.new" -name KindlePreviewerCLI.exe -print -quit)
    if [ -z "$cli" ]; then
        rm -rf -- "$DATA/app.new"
        fail "w instalatorze nie ma KindlePreviewerCLI.exe – ta wersja Kindle Previewer nie jest obsługiwana." \
             "there is no KindlePreviewerCLI.exe in the installer - this version of Kindle Previewer is not supported."
    fi
    dir=$(dirname -- "$cli")
    # the version is in AppxManifest.xml at the top of the msix
    PREVIEWER_VERSION=$(find "$DATA/app.new" -maxdepth 2 -name AppxManifest.xml \
        -exec sed -n 's/.*<Identity[^>]*Version="\([0-9.]*\)".*/\1/p' {} + 2>/dev/null | head -1 || true)
    # the previous version is kept until the test conversion passes
    if [ -d "$DATA/app" ]; then
        mv -- "$DATA/app" "$DATA/app.old"
    fi
    mv -- "$dir" "$DATA/app"
    rm -rf -- "$DATA/app.new"
    say "Kindle Previewer ${PREVIEWER_VERSION:-?} w $DATA/app" \
        "Kindle Previewer ${PREVIEWER_VERSION:-?} in $DATA/app"
}

prefix_ready() {
    podman_run -v "$VOLUME:/wine:U" "$IMAGE" grep -q 'nsiproxy]' /wine/system.reg 2>/dev/null
}

# new Wine settings, made by the Wine of the current image
make_prefix() {
    podman volume rm -f "$VOLUME" >/dev/null 2>&1 || true
    podman volume create "$VOLUME" >/dev/null
    # Wine writes its settings when wineserver ends: wait for it, before the
    # container is stopped
    podman_run --timeout 600 -v "$VOLUME:/wine:U" "$IMAGE" \
        sh -c 'wine64 wineboot -i && wineserver -w' >/dev/null 2>&1 || true
    prefix_ready && return 0
    podman volume rm -f "$VOLUME" >/dev/null 2>&1 || true
    return 1
}

prepare_wine() {
    step "Ustawienia Wine (pierwszy raz ok. pół minuty)" \
         "Wine settings (the first time about half a minute)"
    # an unfinished prefix (e.g. an interrupted run) is started again, and
    # a new Wine gets new settings
    if [ -z "$WINE_CHANGED" ] && prefix_ready; then
        say "Już są." "Already there."
        return
    fi
    if ! make_prefix; then
        fail "Wine nie przygotowało ustawień (brak usługi nsiproxy). Uruchom skrypt jeszcze raz; jeśli to się powtórzy, zgłoś błąd w epubQTools." \
             "Wine did not prepare its settings (the nsiproxy service is missing). Run the script again; if it happens again, report it to epubQTools."
    fi
    say "Gotowe." "Done."
}

write_helpers() {
    step "Pomocnicze skrypty dla KFX Output" "Helper scripts for KFX Output"
    rm -rf -- "$DATA/bin.old"
    if [ -n "$OLD_READY" ] && [ -d "$DATA/bin" ]; then
        cp -a -- "$DATA/bin" "$DATA/bin.old"
    fi
    mkdir -p "$DATA/bin" "$DATA/prefix/dosdevices"
    # KFX Output reads the results through <WINEPREFIX>/dosdevices/z:
    ln -sfn / "$DATA/prefix/dosdevices/z:"

    cat > "$DATA/bin/wine64" <<EOF
#!/usr/bin/env bash
# Made by prepare-kindle-previewer.sh (epubQTools). Stand-in for wine64 for
# KFX Output: runs Wine in the container $IMAGE. The home folder and the
# temporary folders are visible in the container at the same paths.
IMAGE=$IMAGE
VOLUME=$VOLUME
EOF
    cat >> "$DATA/bin/wine64" <<'EOF'
mounts=()
declare -A seen
add() {
    local d
    for d in "$@"; do
        [ -n "$d" ] && [ -d "$d" ] || continue
        d=$(realpath -ms -- "$d")
        [ -n "${seen[$d]:-}" ] && continue
        seen[$d]=1
        mounts+=(-v "$d:$d")
    done
}
add "$HOME" "$(realpath -- "$HOME")" /tmp "${TMPDIR:-}" "${TEMP:-}" "${TMP:-}"
# Kindle Previewer works on a book in its own folder named after the book and
# fails when the folder is left from an earlier run of the same book. KFX
# Output removes it only on Windows, so this is done here: before the run
# (left by an interrupted run) and after it (a few MB for every book; KFX
# Output reads the results and the logs from its own output folder).
leftover=
if [ "${1##*/}" = KindlePreviewerCLI.exe ] && [ -n "${2:-}" ]; then
    name=${2##*\\}; name=${name##*/}
    base=${name%.*}; ext=${name##*.}
    [ "$base" = "$name" ] && ext=
    leftover="kpr_cli_${base//./}${ext:+_$ext}"
fi
exec podman run --rm --userns=keep-id --security-opt label=disable \
    -e WINEDEBUG=-all -e WINEPREFIX=/wine -e LC_CTYPE=C.UTF-8 -e KPR_LEFTOVER="$leftover" \
    -v "$VOLUME:/wine:U" "${mounts[@]}" -w "$PWD" "$IMAGE" sh -c '
        case "$KPR_LEFTOVER" in
            kpr_cli_?*) rm -rf /wine/drive_c/users/*/AppData/Local/Temp/"$KPR_LEFTOVER" ;;
        esac
        wine64 "$@"
        rc=$?
        wineserver -w
        case "$KPR_LEFTOVER" in
            kpr_cli_?*) rm -rf /wine/drive_c/users/*/AppData/Local/Temp/"$KPR_LEFTOVER" ;;
        esac
        exit $rc' wine64 "$@"
EOF

    cat > "$DATA/bin/winepath" <<'EOF'
#!/usr/bin/env bash
# Made by prepare-kindle-previewer.sh (epubQTools). Stand-in for winepath -w
# for KFX Output: /a/b -> Z:\a\b (in the container Z: is /).
[ "${1:-}" = -w ] && shift
for p in "$@"; do
    p=$(realpath -ms -- "$p")
    printf 'Z:%s\n' "${p//\//\\}"
done
EOF
    chmod +x "$DATA/bin/wine64" "$DATA/bin/winepath"
    say "W $DATA/bin" "In $DATA/bin"
}

test_conversion() {
    step "Próbna konwersja (ok. minuty)" "Test conversion (about a minute)"
    local t=$DATA/test
    rm -rf -- "$t"
    mkdir -p "$t/book/META-INF" "$t/book/OEBPS" "$t/out"
    printf 'application/epub+zip' > "$t/book/mimetype"
    cat > "$t/book/META-INF/container.xml" <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>
</container>
EOF
    cat > "$t/book/OEBPS/content.opf" <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="2.0" unique-identifier="id">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:title>Test</dc:title><dc:creator>epubQTools</dc:creator>
    <dc:language>en</dc:language><dc:identifier id="id">epubqtools-kindle-previewer-test</dc:identifier>
  </metadata>
  <manifest>
    <item id="text" href="text.xhtml" media-type="application/xhtml+xml"/>
    <item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>
  </manifest>
  <spine toc="ncx"><itemref idref="text"/></spine>
</package>
EOF
    cat > "$t/book/OEBPS/toc.ncx" <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">
  <head><meta name="dtb:uid" content="epubqtools-kindle-previewer-test"/></head>
  <docTitle><text>Test</text></docTitle>
  <navMap><navPoint id="p1" playOrder="1"><navLabel><text>Test</text></navLabel><content src="text.xhtml"/></navPoint></navMap>
</ncx>
EOF
    cat > "$t/book/OEBPS/text.xhtml" <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN" "http://www.w3.org/TR/xhtml11/DTD/xhtml11.dtd">
<html xmlns="http://www.w3.org/1999/xhtml"><head><title>Test</title></head>
<body><h1>Test</h1><p>A short test book made by the Kindle Previewer setup script of epubQTools.</p></body></html>
EOF
    podman_run -v "$t:$t" -w "$t/book" "$IMAGE" sh -c '
        7z a -tzip -mx0 ../test.epub mimetype >/dev/null &&
        7z a -tzip -mx9 ../test.epub META-INF OEBPS >/dev/null'
    (cd "$t/out" && timeout 900 "$DATA/bin/wine64" "$DATA/app/KindlePreviewerCLI.exe" \
        "$("$DATA/bin/winepath" -w "$t/test.epub")" --convert --locale en \
        --output "$("$DATA/bin/winepath" -w "$t/out")" > "$t/log.txt" 2>&1) || true
    if grep -q '"Supported","Success"' "$t/out/Summary_Log.csv" 2>/dev/null &&
       find "$t/out" -name '*.kpf' | grep -q .; then
        rm -rf -- "$t"
        say "Udana." "Successful."
    else
        tail -15 "$t/log.txt" >&2 || true
        local hint_pl= hint_en=
        if [ -z "$UPDATE_WINE" ]; then
            hint_pl=" Nowy Kindle Previewer może potrzebować nowszego Wine: bash $0 --update-wine"
            hint_en=" A new Kindle Previewer may need a newer Wine: bash $0 --update-wine"
        fi
        fail "próbna konwersja się nie udała (komunikaty wyżej, całość w $t). Uruchom skrypt jeszcze raz; jeśli to się powtórzy, zgłoś błąd w epubQTools.$hint_pl" \
             "the test conversion failed (messages above, everything in $t). Run the script again; if it happens again, report it to epubQTools.$hint_en"
    fi
}

# Contents of the "ready" file of a working setup from an earlier run: the
# plugin uses only a finished setup, and when this run fails, the previous
# Kindle Previewer is brought back.
OLD_READY=
FINISHED=
UPDATE_WINE=
OLD_IMAGE_ID=
OLD_BASE_ID=
OLD_WINE=
WINE_CHANGED=

restore_previous() {
    set +e
    [ -n "$FINISHED" ] && return
    rm -rf -- "$DATA/app.new"
    if [ -z "$OLD_READY" ]; then
        # nothing worked before: the new image stays for the next try
        [ -n "$OLD_IMAGE_ID" ] && podman image rm "$OLD_IMAGE_ID" >/dev/null 2>&1
        return
    fi
    if [ -n "$OLD_IMAGE_ID" ] && [ "$(image_id "$IMAGE")" != "$OLD_IMAGE_ID" ]; then
        local new_id
        new_id=$(image_id "$IMAGE")
        podman tag "$OLD_IMAGE_ID" "$IMAGE"
        [ -n "$new_id" ] && podman image rm "$new_id" >/dev/null 2>&1
        if [ -n "$WINE_CHANGED" ]; then
            printf '\n' >&2
            say "Przywracam poprzednie Wine (ok. pół minuty)…" \
                "Bringing back the previous Wine (about half a minute)..." >&2
            if ! make_prefix; then
                say "BŁĄD: nie udało się przywrócić ustawień Wine. Uruchom skrypt jeszcze raz." \
                    "ERROR: the Wine settings could not be brought back. Run the script again." >&2
                return
            fi
        fi
    fi
    if [ -d "$DATA/app.old" ]; then
        rm -rf -- "$DATA/app"
        mv -- "$DATA/app.old" "$DATA/app"
    fi
    if [ -d "$DATA/bin.old" ]; then
        rm -rf -- "$DATA/bin"
        mv -- "$DATA/bin.old" "$DATA/bin"
    fi
    printf '%s\n' "$OLD_READY" > "$DATA/ready"
    local version
    version=$(printf '%s\n' "$OLD_READY" | sed -n 's/^version=//p')
    printf '\n' >&2
    say "Przywrócony poprzedni Kindle Previewer ${version} – KFX działa tak jak przedtem." \
        "The previous Kindle Previewer ${version} is brought back - KFX works as before." >&2
}

main() {
    case "${1:-}" in
        -h|--help) usage; exit 0 ;;
        --remove) remove_all; exit 0 ;;
        --update-wine) UPDATE_WINE=1; shift ;;
    esac
    case "${1:-}" in
        -*) usage >&2; exit 2 ;;
    esac
    check_system
    find_installer "${1:-}"
    if [ -f "$DATA/ready" ] && [ -d "$DATA/app" ]; then
        OLD_READY=$(cat -- "$DATA/ready")
    fi
    trap restore_previous EXIT
    trap 'exit 130' INT TERM
    # the plugin uses only a finished setup
    rm -f -- "$DATA/ready"
    build_image
    if [ -n "$INSTALLER" ]; then
        unpack_previewer
    else
        PREVIEWER_VERSION=$(printf '%s\n' "$OLD_READY" | sed -n 's/^version=//p')
        step "Kindle Previewer" "Kindle Previewer"
        say "Nie znalazłem instalatora – zostaje przygotowany już Kindle Previewer ${PREVIEWER_VERSION}." \
            "No installer found - the Kindle Previewer ${PREVIEWER_VERSION} prepared before is kept."
    fi
    prepare_wine
    write_helpers
    test_conversion
    rm -rf -- "$DATA/app.old" "$DATA/bin.old"
    local old
    for old in $(other_images); do
        say "Usuwam stary obraz $old." "Removing the old image $old."
        podman image rm "$old" >/dev/null 2>&1 || true
    done
    if [ -n "$OLD_IMAGE_ID" ]; then
        podman image rm "$OLD_IMAGE_ID" >/dev/null 2>&1 || true
        # the old base image, when a new one was downloaded (left alone when
        # other images use it)
        if [ -n "$OLD_BASE_ID" ] && [ "$(image_id "$BASE_IMAGE")" != "$OLD_BASE_ID" ]; then
            podman image rm "$OLD_BASE_ID" >/dev/null 2>&1 || true
        fi
    fi
    printf 'script=%s\nversion=%s\nprepared=%s\n' "$SCRIPT_VERSION" "${PREVIEWER_VERSION:-}" \
        "$(date '+%Y-%m-%d %H:%M')" > "$DATA/ready"
    FINISHED=1
    printf '\n'
    say "Gotowe. Kindle Previewer ${PREVIEWER_VERSION:-} jest przygotowany. W calibre zaznacz w ustawieniach
epubQTools „Zrób też KFX” (potrzebna jest też wtyczka KFX Output)." \
        "Done. Kindle Previewer ${PREVIEWER_VERSION:-} is prepared. In calibre turn on \"Make also KFX\"
in the epubQTools settings (the KFX Output plugin is needed too)."
    if [ -n "$INSTALLER" ]; then
        say "Instalator Kindle Previewer ($INSTALLER) nie jest już potrzebny." \
            "The Kindle Previewer installer ($INSTALLER) is not needed any more."
    fi
}

main "$@"
