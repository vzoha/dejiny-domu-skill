"""export_web.prameny_do_poznamek: odkaz na pramen za větou → poznámka pod čarou, odkaz uprostřed věty zůstane."""
import ast, os, re, unittest

# export_web.py se při importu hned ptá na složku projektu, proto jen funkce a její vzory ze zdrojáku.
VZORY = {"ODKAZ_NA_PRAMEN", "LIBOVOLNY_ODKAZ", "POZNAMKA", "ZKRATKA"}
ZDROJ = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "skills", "dejiny-domu", "tools", "export_web.py")
_strom = ast.parse(open(ZDROJ, encoding="utf-8").read())
_uzly = [n for n in _strom.body if (isinstance(n, ast.FunctionDef) and n.name == "prameny_do_poznamek")
         or (isinstance(n, ast.Assign) and any(getattr(t, "id", "") in VZORY for t in n.targets))]
_ns = {"re": re}
exec(compile(ast.Module(body=_uzly, type_ignores=[]), ZDROJ, "exec"), _ns)
f = _ns["prameny_do_poznamek"]


class PramenyDoPoznamek(unittest.TestCase):
    def test_odkaz_za_vetou(self):
        out = f("Ves vyhořela. [Noviny](/zdroj/pozar/) Pak ji obnovili. [Kniha](https://ndk.cz/x)\n")
        self.assertIn("Ves vyhořela.[^pramen-1] Pak ji obnovili.[^pramen-2]", out)
        self.assertIn("[^pramen-1]: [Noviny](/zdroj/pozar/)", out)
        self.assertIn("[^pramen-2]: [Kniha](https://ndk.cz/x)", out)

    def test_vic_pramenu_za_sebou_bez_oddelovace(self):
        out = f("Text. [A](/zdroj/a/) · [B](/zdroj/b/)\n")
        self.assertIn("Text.[^pramen-1][^pramen-2]", out)

    def test_uprostred_vety_a_stranky_webu_zustanou(self):
        md = "Podle [zápisu](/zdroj/a/) z roku 1900 stál [dům čp. 3](/dum/3/). [Celý příběh →](/pribehy/obec/)\n"
        self.assertEqual(f(md), md)

    def test_poznamky_nadpisy_a_obrazky_se_nemeni(self):
        md = "---\ntitle: X\n---\n# Nadpis [A](/zdroj/a/)\nText.[^1]\n\n[^1]: [Mapa](/zdroj/m/)\n![obr](https://x/y.jpg)\n"
        self.assertEqual(f(md), md)


class RetezZaKterymVetaPokracuje(unittest.TestCase):
    """Pramen za koncem věty, za kterým věta pokračuje, zůstane odkazem: jinak by z textu zmizel podmět věty."""

    def beze_zmeny(self, md):
        self.assertEqual(f(md), md)

    def test_odkaz_na_zacatku_vety_zustane(self):
        self.beze_zmeny("Dům prodali. [J. Novák a K. Malá (2003)](https://example.org/a) ji jmenují Hájenka.\n")

    def test_odkaz_s_carkou_zustane(self):
        self.beze_zmeny("Rod vymřel. [Jan Novák](/zdroj/a/), autor kroniky, píše o požáru.\n")

    def test_zustaly_odkaz_nespotrebuje_cislo(self):
        out = f("Dům prodali. [A](/zdroj/a/) ji jmenují Hájenka. [B](/zdroj/b/)\n")
        self.assertIn("Dům prodali. [A](/zdroj/a/) ji jmenují Hájenka.[^pramen-1]", out)
        self.assertIn("[^pramen-1]: [B](/zdroj/b/)", out)
        self.assertNotIn("pramen-2", out)

    def test_odkaz_na_zacatku_radku(self):
        self.beze_zmeny("Dům prodali.\n[J. Novák](/zdroj/a/) ji jmenuje Hájenka.\n")

    def test_poznamka_a_pokracovani_zustane(self):
        self.beze_zmeny("Ves vyhořela. [Kronika](/zdroj/a/)[^1] uvádí příčinu.\n")

    def test_pred_poznamkou_na_konci(self):
        self.assertIn("Text.[^pramen-1][^1]\n", f("Text. [A](/zdroj/a/)[^1]\n"))

    def test_retez_pred_datem_zustane_cely(self):
        self.beze_zmeny("Ves vyhořela. [A](/zdroj/a/) · [B](/zdroj/b/) 1. května ji obnovili.\n")

    def test_zkratka_neni_konec_vety(self):
        self.beze_zmeny("Šlo o dům č. [76](/zdroj/a/)\n")
        self.beze_zmeny("Šlo o dům č. [76](/zdroj/a/) · [Mapa](/zdroj/b/)\n")   # celý řetěz, ne jen první pramen

    def test_kratke_slovo_mimo_seznam(self):
        self.assertIn("bylo jí 51 let.[^pramen-1]\n", f("Zemřela, bylo jí 51 let. [Zápis](/zdroj/a/)\n"))

    def test_mekky_zlom_radku(self):
        self.beze_zmeny("Dům prodali. [J. Novák](/zdroj/a/)\nho popisuje.\n")

    def test_odsazene_pokracovani(self):
        self.beze_zmeny("- Dům prodali. [J. Novák](/zdroj/a/)\n  ho popisuje.\n")
        self.beze_zmeny("> Dům prodali. [J. Novák](/zdroj/a/)\n> ho popisuje.\n")

    def test_polozka_vyctu_zustane(self):
        self.beze_zmeny("Prameny:\n\n1. [Kronika](/zdroj/a/)\na) [Zápis](/zdroj/b/)\n")

    def test_retez_konci_odkazem_na_stranku(self):
        self.assertIn("Text.[^pramen-1] · [Mapy](/mapy/)\n", f("Text. [A](/zdroj/a/) · [Mapy](/mapy/)\n"))

    def test_retez_s_mezerou(self):
        self.assertIn("Text.[^pramen-1][^pramen-2]\n", f("Text. [A](/zdroj/a/) [B](/zdroj/b/)\n"))

    def test_diakritika_uvozovka_a_mezery(self):
        self.assertIn("Dům prodali.[^pramen-1] Řeka ho vzala.", f("Dům prodali. [A](/zdroj/a/) Řeka ho vzala.\n"))
        self.beze_zmeny("Dům prodali. [A](/zdroj/a/) „Starý“ dům stál dál.\n")
        self.assertIn("Dům prodali.[^pramen-1]  \n", f("Dům prodali. [A](/zdroj/a/)  \n"))


class CelyRetezAZalomeni(unittest.TestCase):
    """Řetěz se rozhodne celý i tehdy, když první odkaz stojí uprostřed věty; další řádek se posoudí jako pokračování."""

    def beze_zmeny(self, md):
        self.assertEqual(f(md), md)

    def test_retez_na_zacatku_radku_a_ve_vete(self):
        for odd in (" · ", " ", ""):
            self.beze_zmeny(f"- [Kronika](/zdroj/a/){odd}[Matrika](/zdroj/b/)\n")
            self.beze_zmeny(f"Viz [Kronika](/zdroj/a/){odd}[Matrika](/zdroj/b/)\n")

    def test_zalomeni_pred_cislem_uvozovkou_a_oddelovacem(self):
        self.beze_zmeny("Dům prodali. [Jan Novák](/zdroj/a/)\n1. května převzal klíče.\n")
        self.beze_zmeny("Dům prodali. [Kronika](/zdroj/a/)\n„Starý“ dům stál dál.\n")
        self.beze_zmeny("Ves vyhořela. [A](/zdroj/a/)\n· [B](/zdroj/b/) uvádějí jiný rok.\n")
        self.beze_zmeny("Dům prodali. [Kronika](/zdroj/a/)\n*uvádí* požár.\n")

    def test_zalomeni_pred_novou_vetou(self):
        self.assertIn("Dům prodali.[^pramen-1]\nŘeka ho vzala.", f("Dům prodali. [A](/zdroj/a/)\nŘeka ho vzala.\n"))
        self.assertIn("Text.[^pramen-1]\n\nDalší odstavec.", f("Text. [A](/zdroj/a/)\n\nDalší odstavec.\n"))
        self.assertIn("> Dům prodali.[^pramen-1]\n> Řeka", f("> Dům prodali. [A](/zdroj/a/)\n> Řeka ho vzala.\n"))

    def test_za_dvojteckou_zustane(self):
        self.beze_zmeny("Uvádí to kniha: [Novák (2003)](/zdroj/a/)\n")


if __name__ == "__main__":
    unittest.main()
