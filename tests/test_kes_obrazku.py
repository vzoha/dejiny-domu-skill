"""Testy keše obrázků s rámečky (kes_obrazku.py): klíč podle obsahu, ověření položky, úklid, volba složky. Bez magick."""
import os, shutil, sys, tempfile, time, unittest

TOOLS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "skills", "dejiny-domu", "tools")
sys.path.insert(0, TOOLS)
import kes_obrazku as K  # noqa: E402

BOX = [[0.1, 0.2, 0.3, 0.4]]


def cti(p):
    with open(p, "rb") as f:
        return f.read()


def pis(p, data):
    with open(p, "wb") as f:
        f.write(data)


class KesTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.kes = os.path.join(self.tmp, "kes")

    def tearDown(self):
        for koren, slozky, _ in os.walk(self.tmp):
            for s in slozky:
                os.chmod(os.path.join(koren, s), 0o755)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def k(self, **zmena):
        a = {"zdroj": b"zdroj", "vyrez": b"vyrez", "boxes": BOX, "magick_verze": b"IM 7", "kod": "abc"}
        a.update(zmena)
        return K.klic(**a)

    def test_klic_podle_obsahu(self):
        self.assertRegex(self.k(), r"\A[0-9a-f]{64}\Z")
        self.assertEqual(self.k(), self.k())   # cesta ani jméno v klíči nejsou: tentýž obsah = tentýž klíč
        for zmena in ({"zdroj": b"zdroj2"}, {"vyrez": b"vyrez2"}, {"boxes": [[0.1, 0.2, 0.3, 0.41]]},
                      {"boxes": BOX + BOX}, {"magick_verze": b"IM 7.1"}, {"kod": "abd"}):
            self.assertNotEqual(self.k(), self.k(**zmena), zmena)

    def test_vydej_vrati_presne_bajty(self):
        dst = os.path.join(self.tmp, "a.jpg")
        self.assertFalse(K.vydej(self.kes, self.k(), dst))   # chybí
        self.assertTrue(K.uloz(self.kes, self.k(), b"\xff\xd8JPEG\n\x00bajty"))
        self.assertTrue(K.vydej(self.kes, self.k(), dst))
        self.assertEqual(cti(dst), b"\xff\xd8JPEG\n\x00bajty")

    def test_vadna_polozka_se_nevyda(self):
        dst = os.path.join(self.tmp, "a.jpg")
        k = self.k()
        p = os.path.join(self.kes, k + ".kes")
        for vada in (lambda d: d[:-1] + bytes([d[-1] ^ 1]), lambda d: d[:-3]):   # převrácený bit, zkrácení
            K.uloz(self.kes, k, b"obsah obrazku")
            data = cti(p)
            pis(p, vada(data))
            self.assertFalse(K.vydej(self.kes, k, dst))
            self.assertFalse(os.path.exists(p))   # smazaná, příště se nakreslí znovu
            self.assertFalse(os.path.exists(dst))

    def test_cizi_polozka_se_nevyda(self):   # platná položka přejmenovaná / zkopírovaná pod jiný klíč
        a, b = self.k(), self.k(zdroj=b"jiny")
        K.uloz(self.kes, a, b"obrazek A")
        shutil.copy(os.path.join(self.kes, a + ".kes"), os.path.join(self.kes, b + ".kes"))
        self.assertFalse(K.vydej(self.kes, b, os.path.join(self.tmp, "b.jpg")))

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root smí zapisovat všude")
    def test_nezapisovatelna_slozka(self):
        os.makedirs(self.kes)
        os.chmod(self.kes, 0o555)
        self.assertFalse(K.uloz(self.kes, self.k(), b"x"))
        self.assertEqual(os.listdir(self.kes), [])

    def test_uklid_nad_limitem(self):
        os.makedirs(self.kes)
        cizi = ["poznamky.txt", "a.jpg", "0" * 64 + ".jpg"]
        for j in cizi:
            pis(os.path.join(self.kes, j), b"x" * 100)
            os.utime(os.path.join(self.kes, j), (1, 1))   # nejstarší, a přesto zůstanou
        klice = [self.k(zdroj=bytes([i])) for i in range(3)]
        for i, k in enumerate(klice):
            K.uloz(self.kes, k, b"x" * 10)
            os.utime(os.path.join(self.kes, k + ".kes"), (1000 + i, 1000 + i))
        velikost = os.path.getsize(os.path.join(self.kes, klice[0] + ".kes"))
        self.assertEqual(K.uklid(self.kes, limit=3 * velikost), 0)   # součet = limit → nic
        self.assertEqual(K.uklid(self.kes, limit=3 * velikost - 1), 1)
        zbyva = set(os.listdir(self.kes))
        self.assertNotIn(klice[0] + ".kes", zbyva)   # nejdéle nepoužitá
        self.assertTrue({klice[1] + ".kes", klice[2] + ".kes", *cizi} <= zbyva)

    def test_uklid_starych_zbytku_zapisu(self):
        os.makedirs(self.kes)
        stary, novy = (os.path.join(self.kes, self.k(zdroj=z) + ".kes.123.tmp") for z in (b"1", b"2"))
        for p in (stary, novy):
            pis(p, b"x")
        os.utime(stary, (time.time() - 7200,) * 2)
        self.assertEqual(K.uklid(self.kes), 1)
        self.assertEqual(os.listdir(self.kes), [os.path.basename(novy)])   # běžící zápis jiného exportu zůstane

    def test_adresar(self):
        proj = os.path.join(self.tmp, "proj")
        public = os.path.join(proj, "web", "public", "zdroje")
        os.makedirs(public)
        self.assertEqual(K.adresar({}, [proj]), (os.path.realpath(K.vychozi()), None))
        self.assertEqual(K.adresar({K.PROMENNA: "0"}, [proj]), (None, None))
        slozka, var = K.adresar({K.PROMENNA: "kes"}, [proj])
        self.assertIsNone(slozka)
        self.assertIn("absolutní", var)
        self.assertEqual(K.adresar({K.PROMENNA: self.kes}, [proj]), (os.path.realpath(self.kes), None))
        sourozenec = os.path.join(self.tmp, "proj-kes")
        self.assertEqual(K.adresar({K.PROMENNA: sourozenec}, [proj])[0], os.path.realpath(sourozenec))
        odkaz = os.path.join(self.tmp, "odkaz")
        os.symlink(public, odkaz)   # symlink na podsložku zakázané složky
        for cesta in (os.path.join(proj, "web", "kes"), os.path.join(odkaz, "kes"), os.path.join(public, "a", "b")):
            slozka, var = K.adresar({K.PROMENNA: cesta}, [proj])
            self.assertIsNone(slozka, cesta)
            self.assertTrue(var.startswith("POZOR: keš obrázků s rámečky ("), var)

    def test_adresar_symlink_ven_z_public(self):   # public/zdroje přesunutá jinam odkazem: keš pod ní je pořád v public/
        proj = os.path.join(self.tmp, "proj")
        os.makedirs(os.path.join(proj, "web", "public"))
        jinde = os.path.join(self.tmp, "jiny-disk")
        os.makedirs(jinde)
        os.symlink(jinde, os.path.join(proj, "web", "public", "zdroje"))
        slozka, var = K.adresar({K.PROMENNA: os.path.join(proj, "web", "public", "zdroje", "kes")}, [proj])
        self.assertIsNone(slozka)
        self.assertIn("leží v projektu", var)
        self.assertEqual(K.adresar({K.PROMENNA: os.path.join(jinde, "kes")}, [proj])[0],
                         os.path.realpath(os.path.join(jinde, "kes")))   # tatáž složka zadaná přímo je mimo projekt

    def test_adresar_jina_velikost_pismen(self):   # macOS: disk bez rozlišení velikosti písmen
        proj = os.path.join(self.tmp, "proj")
        os.makedirs(proj)
        jinak = os.path.join(self.tmp, "PROJ")
        if not os.path.exists(jinak):
            self.skipTest("disk rozlišuje velikost písmen")
        self.assertIsNone(K.adresar({K.PROMENNA: os.path.join(jinak, "web", "kes")}, [proj])[0])

    def test_kes_lina_a_vypnuta(self):
        volani = []
        kes = K.Kes([self.tmp + "-nic"], lambda: volani.append(1) or None, "kod", env={K.PROMENNA: self.kes})
        self.assertEqual(volani, [])   # bez prvního kreslení se nic nezjišťuje
        self.assertIsNone(kes.ziskej())   # bez magick keš nikdy neodpovídá
        self.assertIsNone(K.Kes([], lambda: "magick", "kod", env={K.PROMENNA: "0"}).ziskej())


if __name__ == "__main__":
    unittest.main()
