"""Založí nový projekt dějin domu / obce ze šablony skillu.

Použití: python3 <skill>/tools/novy_projekt.py <cílová složka> [--bez-webu]

--bez-webu: projekt jen s daty (web/ se nezaloží ani neaktualizuje), třeba když stačí PDF nebo přepisy.

Vytvoří: data/ (prázdné kostry nebo ukázka), web/ (Astro web, ne s --bez-webu), tools/ (kopie nástrojů),
vyrezy/, zdroje/, dokumenty/, pracovni/, CLAUDE.md, .gitignore, .gitattributes (konce řádků LF i na Windows)
a .claude/launch.json (náhled v Claude desktop), v .claude/settings.json hook tools/hlidac.py
(síť k archivům jen přes slusne.py – existující nastavení zůstane).
Existující data nepřepisuje.
Odkazy (symlinky): složky, do kterých nástroj zapisuje (data/, web/ a podsložky šablony, tools/, .claude/), odkazem
být nesmí – nástroj pak skončí dřív, než cokoli změní. Odkazy jinde (pracovni/…, .claude/skills/…) jsou v pořádku.
Aktualizace staršího projektu (znovu spustit na stejnou složku): tools/ se přepíše vždy. Soubory webu, které se liší
od nové šablony, se aktualizují a jejich staré verze se nejdřív uloží do pracovni/zaloha_web_<datum>/.
Projekt s vlastním gitem (složka projektu = kořen repa) si šablonu z minulé aktualizace pamatuje (ref
refs/dejiny-domu/sablona). Podle ní pozná vlastní úpravy: upravený soubor sloučí s novou šablonou (git merge-file),
smazaný nevrátí. Bez gitu, nebo poprvé, se soubor lišící se od nové šablony přepíše.
"""
import json, os, shutil, subprocess, sys, tempfile, time
for _s in (sys.stdout, sys.stderr):   # UTF-8 výstup i na Windows bez -X utf8 (cp1250 neumí třeba „→“)
    if hasattr(_s, "reconfigure"):
        _s.reconfigure(encoding="utf-8", errors="replace")

SKILL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VYNECHAT = ("node_modules", "dist", ".astro", "__pycache__")   # složky šablony, které se nekopírují
# Soubory šablony pod jiným jménem: adresář pluginů Anthropicu nepřijme package.json se „scripts“ ani .npmrc
# od neověřených autorů; v projektu musí mít správné jméno.
PREJMENOVAT = {"package.sablona.json": "package.json", "npmrc.sablona": ".npmrc"}


def copy(src, out):
    if os.path.islink(out):   # nepsat přes symlink mimo projekt
        os.remove(out)
    shutil.copy2(src, out)


def odkazy_v_cilech(dst, s_webem):
    """Složky projektu, do kterých se bude zapisovat a které jsou odkazem jinam (zápis by šel mimo projekt)."""
    cile = [os.path.join(dst, d) for d in ("tools", ".claude")]
    for sub in ("data", "web") if s_webem else ("data",):
        src = os.path.join(SKILL, "template", sub)
        for base, dirs, _ in os.walk(src):
            dirs[:] = [d for d in dirs if d not in VYNECHAT]
            cile.append(os.path.normpath(os.path.join(dst, sub, os.path.relpath(base, src))))
    return [c for c in cile if os.path.islink(c)]


def lf(data):
    return data.replace(b"\r\n", b"\n")


def precti(path):
    with open(path, "rb") as f:
        return f.read()


def stejny_text(a, b):
    """Stejný obsah bez ohledu na konce řádků (.sh v projektu má vždy LF, skill na Windows může mít CRLF)."""
    return lf(precti(a)) == lf(precti(b))


def soubory_sablony(src):
    """{cesta v projektu (s /): soubor ve skillu} – bez VYNECHAT, s cílovými jmény podle PREJMENOVAT."""
    out = {}
    for base, dirs, files in os.walk(src):
        dirs[:] = [d for d in dirs if d not in VYNECHAT]
        rel = os.path.relpath(base, src)
        for f in files:
            out[os.path.normpath(os.path.join(rel, PREJMENOVAT.get(f, f))).replace(os.sep, "/")] = os.path.join(base, f)
    return out


def copy_tree(src, dst):
    """Zkopíruje chybějící soubory šablony, existující nechá."""
    for rel, new in soubory_sablony(src).items():
        out = os.path.join(dst, rel)
        if not os.path.lexists(out):
            os.makedirs(os.path.dirname(out), exist_ok=True)
            copy(new, out)


SABLONA_REF = "refs/dejiny-domu/sablona"   # šablona webu z minulé aktualizace: základ pro slučování úprav
GIT_ID = {"GIT_AUTHOR_NAME": "dejiny-domu", "GIT_AUTHOR_EMAIL": "dejiny-domu@localhost",
          "GIT_COMMITTER_NAME": "dejiny-domu", "GIT_COMMITTER_EMAIL": "dejiny-domu@localhost"}


def git(dst, *args, env=None, vstup=None):
    """git v projektu; None, když git chybí nebo příkaz selže (aktualizace pak běží bez slučování)."""
    try:
        p = subprocess.run(["git", "-C", dst, *args], capture_output=True, input=vstup,
                           env=env and {**os.environ, **env})
    except OSError:
        return None
    return p.stdout if p.returncode == 0 else None


def vlastni_repo(dst):
    """Je složka projektu kořenem vlastního gitu? (V cizím nebo společném repu by se šablony projektů pletly.)"""
    top = git(dst, "rev-parse", "--show-toplevel")
    return top is not None and os.path.realpath(top.decode("utf-8", "replace").strip()) == os.path.realpath(dst)


def minula_sablona(dst):
    """{cesta: obsah} šablony webu z minulé aktualizace, nebo None (bez gitu, poprvé)."""
    if not vlastni_repo(dst):
        return None
    seznam = git(dst, "ls-tree", "-r", "-z", SABLONA_REF)
    if seznam is None:
        return None
    out = {}
    for radek in filter(None, seznam.split(b"\0")):
        info, cesta = radek.split(b"\t", 1)
        obsah = git(dst, "cat-file", "blob", info.split()[2].decode())
        if obsah is None:
            return None
        out[cesta.decode("utf-8")] = obsah
    return out


def uloz_sablonu(dst, soubory):
    """Uloží {cesta: obsah} jako šablonu pro příští aktualizaci (commit mimo větve projektu, historie se nemění)."""
    if vlastni_repo(dst) and not _uloz_sablonu(dst, soubory):
        print("POZOR: šablonu webu se do gitu nepodařilo uložit – příští aktualizace úpravy nesloučí")


def _uloz_sablonu(dst, soubory):
    with tempfile.TemporaryDirectory() as tmp:
        bloby = []
        for i, obsah in enumerate(soubory.values()):
            bloby.append(os.path.join(tmp, str(i)))
            with open(bloby[-1], "wb") as f:
                f.write(obsah)
        hashe = git(dst, "hash-object", "-w", "--no-filters", "--stdin-paths", vstup="\n".join(bloby).encode())
        if hashe is None:
            return False
        env = {**GIT_ID, "GIT_INDEX_FILE": os.path.join(tmp, "index")}
        index = "".join(f"100644 {sha}\t{cesta}\0" for sha, cesta in zip(hashe.decode().split(), soubory))
        if git(dst, "update-index", "-z", "--index-info", env=env, vstup=index.encode()) is None:
            return False
        strom = git(dst, "write-tree", env=env)
        if strom is None:
            return False
        predchozi = git(dst, "rev-parse", "--verify", "-q", SABLONA_REF)
        rodic = ["-p", predchozi.decode().strip()] if predchozi else []
        commit = git(dst, "commit-tree", strom.decode().strip(), *rodic, "-m", "šablona webu dejiny-domu", env=env)
        return commit is not None and git(dst, "update-ref", SABLONA_REF, commit.decode().strip()) is not None


def sluc(projekt, zaklad, nova):
    """Tříverzové sloučení (git merge-file): (výsledek, počet konfliktů), None při chybě."""
    with tempfile.TemporaryDirectory() as tmp:
        cesty = []
        for jmeno, obsah in (("projekt", projekt), ("zaklad", zaklad), ("nova", nova)):
            cesty.append(os.path.join(tmp, jmeno))
            with open(cesty[-1], "wb") as f:
                f.write(obsah)
        try:
            p = subprocess.run(["git", "merge-file", "-p", "-L", "vaše úprava", "-L", "minulá šablona",
                                "-L", "nová šablona", *cesty], capture_output=True)
        except OSError:
            return None
    return (p.stdout, p.returncode) if 0 <= p.returncode < 128 else None


def aktualizuj_web(src, web, dst, backup):
    """Doplní chybějící soubory šablony; změněné aktualizuje (staré verze do backup/), vlastní úpravy sloučí.
    Vrací {"prepsane", "sloucene", "konflikty", "smazane"}: seznamy cest ve web/, "slucuje": znal minulou šablonu."""
    sablona = soubory_sablony(src)
    minula = minula_sablona(dst)
    vysledek = {k: [] for k in ("prepsane", "sloucene", "konflikty", "smazane")}
    vysledek["slucuje"] = minula is not None
    for rel, new in sablona.items():
        out = os.path.join(web, rel)
        if not os.path.lexists(out):
            if minula is not None and rel in minula:   # uživatel ho smazal – nevracet
                vysledek["smazane"].append(rel)
                continue
            os.makedirs(os.path.dirname(out), exist_ok=True)
            copy(new, out)
            continue
        if os.path.islink(out):
            copy(new, out)
            vysledek["prepsane"].append(rel)
            continue
        zaklad = minula.get(rel) if minula is not None else None
        projekt, nova = precti(out), precti(new)
        if projekt == nova or zaklad is not None and lf(zaklad) == lf(nova):
            continue   # šablona od minula soubor nezměnila: případná vlastní úprava zůstane
        keep = os.path.join(backup, os.path.normpath(rel))
        os.makedirs(os.path.dirname(keep), exist_ok=True)
        shutil.copy2(out, keep)
        upraveny = zaklad is not None and lf(zaklad) != lf(projekt)
        slouceni = sluc(lf(projekt), lf(zaklad), lf(nova)) if upraveny else None
        if slouceni is None:   # bez vlastní úpravy (nebo nejde sloučit) – nová šablona
            copy(new, out)
            vysledek["prepsane"].append(rel)
            continue
        with open(out, "wb") as f:
            f.write(slouceni[0])
        vysledek["konflikty" if slouceni[1] else "sloucene"].append(rel)
    uloz_sablonu(dst, {rel: precti(new) for rel, new in sablona.items()})
    return vysledek


# $CLAUDE_PROJECT_DIR zůstává na složce, kde session začala, i když se pak přesune do projektu: proto záloha
# tools/ v aktuální složce. Chybějící soubor zamítne srozumitelně (Python by skončil kódem 2 = zamítnutí bez vysvětlení,
# a kde chybí `python`, kódem 127 = hook tiše vypnutý).
HOOK = ('f="$CLAUDE_PROJECT_DIR/tools/hlidac.py"; [ -f "$f" ] || f=tools/hlidac.py; '
        '[ -f "$f" ] || { echo "Hlídač archivů (tools/hlidac.py) není ve složce projektu ani v aktuální složce. '
        'Ukonči Claude Code a spusť ho znovu ze složky projektu." >&2; exit 2; }; '
        'python3 -I "$f" 2>/dev/null || python -I -X utf8 "$f"')   # Windows: python3 bývá nefunkční alias
STARE_HOOKY = ('python3 -I "$CLAUDE_PROJECT_DIR/tools/hlidac.py" 2>/dev/null || '
               'python -I -X utf8 "$CLAUDE_PROJECT_DIR/tools/hlidac.py"',)


def pridej_hook(dst):
    """Hook tools/hlidac.py do .claude/settings.json projektu (síť k archivům jen přes slusne.py).
    Existující nastavení zůstane, hook se přidá jen jednou; starý příkaz z dřívější verze nahradí."""
    path = os.path.join(dst, ".claude", "settings.json")
    if os.path.islink(path):   # sdílené nastavení jinde – nepřepisovat
        print(f"POZOR: {path} je odkaz jinam – hook hlidac.py nepřidán (přidej ho tam ručně)")
        return
    try:
        cfg = json.load(open(path, encoding="utf-8-sig")) if os.path.exists(path) else {}
    except ValueError:
        print(f"POZOR: {path} není platný JSON – hook hlidac.py nepřidán (oprav soubor a spusť znovu)")
        return
    pre = cfg.setdefault("hooks", {}).setdefault("PreToolUse", [])
    hooky = [h for m in pre for h in m.get("hooks", []) if "hlidac.py" in h.get("command", "")]
    stare = [h for h in hooky if h["command"] in STARE_HOOKY]
    for h in stare:
        h["command"] = HOOK
    if hooky and not stare:
        return
    if not hooky:
        pre.append({"matcher": "Bash|WebFetch", "hooks": [{"type": "command", "command": HOOK, "timeout": 60}]})
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
        f.write("\n")


def main():
    s_webem = "--bez-webu" not in sys.argv[1:]
    args = [a for a in sys.argv[1:] if a != "--bez-webu"]
    if len(args) != 1 or args[0].startswith("-"):
        sys.exit(__doc__)
    dst = os.path.abspath(os.path.expanduser(args[0]))
    odkazy = odkazy_v_cilech(dst, s_webem)
    if odkazy:
        sys.exit("Projekt nezměněn: tyhle složky jsou odkazem jinam a zápis by šel mimo projekt:\n"
                 + "\n".join(f"  {os.path.relpath(c, dst)} → {os.path.realpath(c)}" for c in odkazy)
                 + "\nNahraď je skutečnými složkami (obsah zkopíruj) a spusť znovu.")
    os.makedirs(dst, exist_ok=True)
    if s_webem and not os.path.isdir(os.path.join(dst, "web")) and git(dst, "rev-parse") is None:
        git(dst, "init", "-q")   # nový projekt: git hned, ať první aktualizace zná šablonu a sloučí úpravy webu
    copy_tree(os.path.join(SKILL, "template", "data"), os.path.join(dst, "data"))
    web_zmeny = None
    if s_webem:
        web = os.path.join(dst, "web")
        backup = os.path.join(dst, "pracovni", "zaloha_web_" + time.strftime("%Y%m%d-%H%M%S"))
        web_zmeny = aktualizuj_web(os.path.join(SKILL, "template", "web"), web, dst, backup)
    tools = os.path.join(dst, "tools")
    os.makedirs(tools, exist_ok=True)
    zaloha_nastroju = os.path.join(dst, "pracovni", "zaloha_tools_" + time.strftime("%Y%m%d-%H%M%S"))
    upravene = []
    for f in os.listdir(os.path.join(SKILL, "tools")):
        if f.endswith((".py", ".sh", ".json")) and f != "novy_projekt.py":   # .json: podminky.json
            new, out = os.path.join(SKILL, "tools", f), os.path.join(tools, f)
            if os.path.isfile(out) and not os.path.islink(out) and not stejny_text(new, out):
                os.makedirs(zaloha_nastroju, exist_ok=True)   # vlastní úprava (nebo starší verze) – nepřijde nazmar
                shutil.copy2(out, os.path.join(zaloha_nastroju, f))
                upravene.append(f)
            copy(new, out)   # nástroje vždy aktualizovat
            if f.endswith(".sh"):   # skill naklonovaný na Windows (core.autocrlf) má CRLF – Git Bash by skript nespustil
                p = os.path.join(tools, f)
                data = open(p, "rb").read()
                if b"\r\n" in data:
                    open(p, "wb").write(data.replace(b"\r\n", b"\n"))
    for d in ("vyrezy", "zdroje", "dokumenty", "pracovni"):
        os.makedirs(os.path.join(dst, d), exist_ok=True)
    os.makedirs(os.path.join(dst, ".claude"), exist_ok=True)
    for name in ("CLAUDE.md", ".gitignore", ".gitattributes", "poznamky_pro_skill.md", os.path.join(".claude", "launch.json")):
        out = os.path.join(dst, name)
        if not os.path.lexists(out):
            copy(os.path.join(SKILL, "template", name), out)
    pridej_hook(dst)
    copy(os.path.join(SKILL, "VERZE"), os.path.join(dst, ".skill_verze"))   # SKILL.md podle něj nabídne aktualizaci
    print("Projekt připraven:", dst)
    if upravene:
        print(f"Nástroje aktualizovány ({len(upravene)}). Předchozí verze jsou v {zaloha_nastroju} – "
              "pokud jste některý upravovali, převezměte úpravu ze zálohy.")
    if web_zmeny:
        vypis_web(web_zmeny, backup)
        if web_zmeny["prepsane"] and not web_zmeny["slucuje"] and not vlastni_repo(dst):
            print("Tip: v projektu s gitem (`git init` ve složce projektu) příští aktualizace vaše úpravy webu sloučí.")


def vypis_web(zmeny, backup):
    def seznam(nadpis, cesty):
        if cesty:
            print(nadpis)
            for f in cesty:
                print("  web/" + f)
    seznam(f"Web aktualizován na novou šablonu ({len(zmeny['prepsane'])} souborů). Původní verze jsou v {backup}:",
           zmeny["prepsane"])
    seznam(f"Vaše úpravy sloučeny s novou šablonou ({len(zmeny['sloucene'])} souborů), původní verze v {backup}:",
           zmeny["sloucene"])
    seznam(f"POZOR – konflikt, vaše úprava a nová šablona mění stejné místo ({len(zmeny['konflikty'])} souborů). "
           "V souboru jsou obě verze mezi <<<<<<< a >>>>>>>; vyber nebo spoj je a značky smaž, jinak se web "
           f"nesestaví (u package-lock.json vezmi novou šablonu a pusť `npm install`). Původní verze v {backup}:",
           zmeny["konflikty"])
    seznam("Smazané soubory šablony nevráceny (pokud chybí omylem, zkopíruj je ze skillu, template/web/):",
           zmeny["smazane"])
    if zmeny["prepsane"] and not zmeny["slucuje"]:
        print("Pokud jste vzhled webu upravovali, převezměte úpravy ze zálohy (vlastní bloky patří do "
              "web/src/doplnky/, ty aktualizace nepřepíše).")
    if zmeny["prepsane"] or zmeny["sloucene"] or zmeny["konflikty"]:
        print("Pak `npm ci` a `npm run data` ve web/.")


if __name__ == "__main__":
    main()
