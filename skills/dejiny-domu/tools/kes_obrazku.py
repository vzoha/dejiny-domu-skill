"""Keš obrázků s rámečky pro export webu (export_web.py, reference/web.md).

Kreslení rámečků do výřezů v plném rozlišení (ImageMagick) je nejpomalejší část exportu a mezi dvěma exporty se
obrázky skoro nemění. Hotový obrázek se proto uloží mimo projekt pod klíčem podle obsahu: sha256 zdroje, webového
výřezu, rámečků, verze ImageMagick a kódu kreslení. Cesta ani jméno místa v klíči nejsou, takže tentýž obsah dá
tytéž bajty v kterémkoli projektu.

Položka je jeden soubor `<klíč>.kes`: řádek `dejiny-domu-kes 1 <klíč> <sha256 obsahu>` a bajty JPEG. Při čtení se
ověří klíč i otisk; vadná položka se smaže a obrázek se nakreslí znovu.

Složka: proměnná DEJINY_OBRAZKY_WEBU (absolutní cesta; 0 = keš vypnutá), jinak ~/.cache/dejiny-domu/obrazky-webu
(na Windows %LOCALAPPDATA%). Nad 5 GB se mažou nejdéle nepoužité položky.
"""
import hashlib, json, os, re, subprocess, time

PROMENNA = "DEJINY_OBRAZKY_WEBU"
LIMIT = 5 * 1024 ** 3
HLAVICKA = b"dejiny-domu-kes 1 "
VZOR = re.compile(r"[0-9a-f]{64}\.kes(\.\d+\.tmp)?")   # úklid maže jen soubory keše, nic jiného ve složce


def vychozi():
    return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".cache"),
                        "dejiny-domu", "obrazky-webu")


def _identita(cesta):
    try:
        st = os.stat(cesta)
    except OSError:
        return None
    return st.st_dev, st.st_ino


def adresar(env, zakazane):
    """(složka keše, None) nebo (None, varování | None). Složka uvnitř zakázané (projekt, výstup webu) se odmítne:
    položky členské verze by se jinak dostaly do sestavení. Porovnává se identita složek na disku (velikost písmen,
    symlinky), ne text cesty."""
    v = env.get(PROMENNA, "")
    if v == "0":
        return None, None
    if v and not os.path.isabs(v):
        return None, f"POZOR: {PROMENNA} není absolutní cesta – export běží bez keše obrázků s rámečky"
    zadana = os.path.abspath(v or vychozi())
    cesta = os.path.realpath(zadana)
    zakaz = {i for i in map(_identita, zakazane) if i}
    for p in (zadana, cesta):   # předkové zadané cesty i skutečné: symlink ven z public/ ani dovnitř neprojde
        while True:
            if _identita(p) in zakaz:
                return None, (f"POZOR: keš obrázků s rámečky ({cesta}) leží v projektu nebo ve výstupu webu – "
                              f"export běží bez ní")
            rodic = os.path.dirname(p)
            if rodic == p:
                break
            p = rodic
    return cesta, None


def klic(zdroj, vyrez, boxes, magick_verze, kod):
    """Klíč položky (64 hex) z bajtů zdroje a webového výřezu, rámečků, výpisu `magick -version` a otisku kódu."""
    h = lambda b: hashlib.sha256(b).hexdigest()   # noqa: E731
    obsah = {"format": 1, "zdroj": h(zdroj), "vyrez": h(vyrez), "ramecky": boxes, "magick": h(magick_verze), "kod": kod}
    return h(json.dumps(obsah, sort_keys=True, separators=(",", ":")).encode())


def _polozka(slozka, k):
    return os.path.join(slozka, k + ".kes")


def vydej(slozka, k, dst):
    """Zapíše uložený obrázek do dst a vrátí True; chybějící nebo vadná položka (cizí klíč, nesedí otisk) → False."""
    p = _polozka(slozka, k)
    try:
        with open(p, "rb") as f:
            data = f.read()
    except OSError:
        return False
    radek, _, obsah = data.partition(b"\n")
    if radek != HLAVICKA + f"{k} {hashlib.sha256(obsah).hexdigest()}".encode():
        try:
            os.remove(p)
        except OSError:
            pass
        return False
    if os.path.lexists(dst):
        os.remove(dst)
    with open(dst, "wb") as f:
        f.write(obsah)
    try:
        os.utime(p)   # pro úklid: naposledy použitá
    except OSError:
        pass
    return True


def uloz(slozka, k, obsah):
    """Uloží bajty obrázku pod klíč (celá položka, nebo nic); False, když do složky nejde zapsat."""
    p = _polozka(slozka, k)
    tmp = f"{p}.{os.getpid()}.tmp"
    try:
        os.makedirs(slozka, exist_ok=True)
        with open(tmp, "wb") as f:
            f.write(HLAVICKA + f"{k} {hashlib.sha256(obsah).hexdigest()}\n".encode() + obsah)
        os.replace(tmp, p)
        return True
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass
        return False


def uklid(slozka, limit=LIMIT):
    """Smaže nejdéle nepoužité položky, dokud keš přesahuje limit, a zbytky přerušených zápisů starší hodiny.
    Vrací počet smazaných souborů."""
    try:
        jmena = [j for j in os.listdir(slozka) if VZOR.fullmatch(j)]
    except OSError:
        return 0
    smazano, polozky, ted = 0, [], time.time()
    for j in jmena:
        p = os.path.join(slozka, j)
        try:
            st = os.stat(p)
        except OSError:
            continue
        if j.endswith(".tmp"):
            if ted - st.st_mtime > 3600:
                try:
                    os.remove(p)
                    smazano += 1
                except OSError:
                    pass
            continue
        polozky.append((st.st_mtime, st.st_size, p))
    celkem = sum(s for _, s, _ in polozky)
    for _, s, p in sorted(polozky):
        if celkem <= limit:
            break
        try:
            os.remove(p)
            smazano += 1
            celkem -= s
        except OSError:
            pass
    return smazano


class Kes:
    """Keš jednoho běhu exportu. Složku a verzi ImageMagick zjistí až u prvního obrázku, který se má kreslit (běh
    bez změn tak nezpomalí). Varování vypíše nejvýš jednou; po chybě zápisu je pro zbytek běhu vypnutá."""

    def __init__(self, zakazane, magick, kod, env=None):
        self.zakazane, self.magick, self.kod = zakazane, magick, kod
        self.env = os.environ if env is None else env
        self.slozka = self.verze = None
        self.zjisteno = False

    def ziskej(self):
        """self, nebo None, když je keš vypnutá."""
        if not self.zjisteno:
            self.zjisteno = True
            slozka, varovani = adresar(self.env, self.zakazane)
            if varovani:
                print(varovani)
            m = self.magick() if slozka else None
            if m:
                try:
                    self.verze = subprocess.run([m, "-version"], capture_output=True, check=True).stdout
                    self.slozka = slozka
                except (OSError, subprocess.CalledProcessError):
                    pass
        return self if self.slozka else None

    def klic(self, zdroj, vyrez, boxes):
        return klic(zdroj, vyrez, boxes, self.verze, self.kod)

    def vydej(self, k, dst):
        return vydej(self.slozka, k, dst)

    def uloz(self, k, obsah):
        if not uloz(self.slozka, k, obsah):
            self.vypni("nejde zapsat")

    def vypni(self, proc):
        """Keš pro zbytek běhu vypnutá, jedno varování (bez klíče obrázku)."""
        print(f"POZOR: keš obrázků s rámečky ({self.slozka}) {proc} – export běží bez ní")
        self.slozka = None

    def uklid(self):
        if self.slozka:   # jen když se keš v tomto běhu použila (složka se zjišťuje až u prvního kreslení)
            uklid(self.slozka)
