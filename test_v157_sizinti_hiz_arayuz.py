#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
v1.5.7 regresyon testleri (yalnızca sentetik veri):
- Gerçek dava denetiminde bulunan 4 sızıntı kalıbı (gruplu TCKN, yapışık / 'T R' IBAN,
  sonda '/' olan telefon, OCR'ı bozuk MRZ satırı)
- Hız değişiklikleri: bayt-aynı kopya gruplama, OCR başlık uyarlama, önbelleklerin doğruluğu
- Arayüz: istatistik kartında değişmeyen seçenek yeniden uygulanmaz (yerleşim döngüsü koruması)
"""
import os
import tempfile
import unittest

from uyap_redactor import MaskRegistry, UyapRedactor as R, _fold_tr


def _tckn(n9: str) -> str:
    a = [int(x) for x in n9]
    a.append(((a[0] + a[2] + a[4] + a[6] + a[8]) * 7 - (a[1] + a[3] + a[5] + a[7])) % 10)
    a.append(sum(a) % 10)
    return "".join(map(str, a))


def _iban24() -> str:
    base = "0006100519786457841326"
    return next(f"{c:02d}" + base for c in range(100) if R._iban_mod97_ok(f"{c:02d}" + base))


class TestSizintiKaliplari(unittest.TestCase):
    def test_vergi_dairesi_no_gruplu_gecerli_tckn(self):
        t = _tckn("109876543")
        g = f"{t[:3]} {t[3:6]} {t[6:9]} {t[9:]}"
        out, st = R.redact_text(f"Av. X - Burdur V.D.No : {g} - Baro Sicil No: 12/34567")
        self.assertNotIn(g, out)
        self.assertEqual(st["tckn"], 1)
        self.assertIn("Baro Sicil No: 12/34567", out)

    def test_bilinen_tckn_farkli_gruplamada(self):
        t = _tckn("234567891")
        s = f"Ref {t[:4]} {t[4:8]} {t[8:]}"
        self.assertNotIn(t[:4] + " " + t[4:8], R.redact_text(s, known_tckns={t})[0])

    def test_bilinmeyen_gecersiz_gruplu_sayi_korunur(self):
        for s in ("Karar No: 2023/123 456 789 01", "Tutar 1.234.567.890,12 TL", "Ref 1098 7654 370"):
            self.assertEqual(R.redact_text(s)[0], s)

    def test_yapisik_ve_ayrik_iban_checksum(self):
        d = _iban24()
        for s in (f"ABC1D TR{d} IBAN".replace(" TR", "TR"), f"T R{d} IBAN numaralı"):
            out, st = R.redact_text(s)
            self.assertNotIn(d, out)
            self.assertGreaterEqual(st["iban"], 1)

    def test_checksum_tutmayan_yapisik_dizi_maskelenmez(self):
        d = _iban24()
        bad = d[:-1] + str((int(d[-1]) + 1) % 10)
        self.assertFalse(R._iban_mod97_ok(bad))
        s = f"KOD9XTR{bad}"
        # Önceki sözcüğe yapışık ve sağlaması tutmayan dizi yeni geçişle maskelenmez
        self.assertIn(bad, R.redact_iban(s)[0])

    def test_telefon_sonda_egik_cizgi(self):
        out = R.redact_text("Adres : X Telefon/Fax: 0532 123 4567/ E-posta : a@b.com")[0]
        self.assertNotIn("0532 123 4567", out)
        self.assertIn("/ E-posta", out)

    def test_telefon_onde_egik_cizgi_esas_korunur(self):
        for s in ("Esas No: 2025/5321234567", "tarih 12/05321234567/"):
            self.assertEqual(R.redact_text(s)[0], s)

    def test_bozuk_mrz_satiri(self):
        txt = "Nüfus cüzdanı\n#### I<TURA12^B345 <3^ 12345678 90<<<\nSOYADI<<ADI<<<<<<<<\nDevam"
        out, st = R.redact_text(txt)
        self.assertNotIn("12345678 90", out)
        self.assertNotIn("SOYADI<<ADI", out)
        self.assertTrue(out.startswith("Nüfus cüzdanı\n#### "))
        self.assertTrue(out.endswith("\nDevam"))
        self.assertGreaterEqual(st["mrz"], 2)


class TestHizDegisiklikleri(unittest.TestCase):
    def test_bayt_ayni_dosya_gruplama(self):
        with tempfile.TemporaryDirectory() as d:
            paths = []
            for name, data in (("a.pdf", b"X"), ("b.pdf", b"Y"), ("c.pdf", b"X"), ("d.pdf", b"X")):
                p = os.path.join(d, name)
                with open(p, "wb") as fh:
                    fh.write(data)
                paths.append(p)
            paths.append(os.path.join(d, "yok.pdf"))
            g = R._group_identical_files(paths, max_workers=2)
            self.assertEqual(g, {0: [0, 2, 3], 1: [1], 4: [4]})
            self.assertEqual(list(g), [0, 1, 4])

    def test_ocr_baslik_uyarlama(self):
        raw = "# a.pdf\n\n### Sayfa 1\n\nmetin"
        self.assertEqual(R._rebase_ocr_header(raw, "/x/a.pdf", "/y/b.pdf"), "# b.pdf\n\n### Sayfa 1\n\nmetin")
        self.assertEqual(R._rebase_ocr_header(raw, "/x/a.pdf", "/x/a.pdf"), raw)
        self.assertEqual(R._rebase_ocr_header("", "/x/a.pdf", "/y/b.pdf"), "")
        self.assertIsNone(R._rebase_ocr_header("beklenmedik", "/x/a.pdf", "/y/b.pdf"))

    def test_token_distance_onbellegi_ayni_sonuc(self):
        R._OCR_TOKDIST_CACHE.clear()
        pairs = [("Yılmaz", "yilmaz"), ("Yrlmaz", "yilmaz"), ("Kaya", "kayra"), ("Ab", "ab"), ("Mehrnet", "mehmet")]
        first = [R._ocr_token_distance(a, b) for a, b in pairs]
        second = [R._ocr_token_distance(a, b) for a, b in pairs]  # önbellekten
        direct = [(0, 0) if _fold_tr(a) == b else R._ocr_token_distance_folded(_fold_tr(a), b) for a, b in pairs]
        self.assertEqual(first, second)
        self.assertEqual(first, direct)
        self.assertEqual(first[0], (0, 0))

    def test_known_values_onbellegi_yeni_etikette_yenilenir(self):
        reg = MaskRegistry()
        self.assertEqual(reg.known_values("hesap", min_len=7), set())
        reg.label("hesap", "12345678")
        self.assertEqual(reg.known_values("hesap", min_len=7), {"12345678"})
        reg.seed("hesap", {"87654321"})
        self.assertEqual(reg.known_values("hesap", min_len=7), {"12345678", "87654321"})
        s = reg.known_values("hesap", min_len=7)
        s.add("x")
        self.assertNotIn("x", reg.known_values("hesap", min_len=7))


class TestYediZipVeEypYapisi(unittest.TestCase):
    def _make_7z(self, root: str, name: str = "ek.7z") -> str:
        import subprocess
        src = os.path.join(root, "pk")
        os.makedirs(os.path.join(src, "k"))
        with open(os.path.join(src, "k", "belge.txt"), "w", encoding="utf-8") as fh:
            fh.write("Şüpheli hakkında tutanak\nT.C. Kimlik No: 10987654322\nTelefon: 0532 123 45 67\n")
        os.symlink("/etc/passwd", os.path.join(src, "k", "baglanti"))
        out = os.path.join(root, name)
        r = subprocess.run(["/usr/bin/tar", "--format", "7zip", "-cf", out, "-C", src, "k"],
                           capture_output=True)
        if r.returncode != 0:
            self.skipTest("bsdtar 7zip yazamıyor")
        return out

    def test_7z_guvenli_acilir_sembolik_bag_silinir(self):
        with tempfile.TemporaryDirectory() as d:
            arc = self._make_7z(d)
            issues = []
            ex = R._extract_archive_safely(arc, os.path.join(d, "x"), issues=issues)
            self.assertEqual([os.path.basename(p) for p in ex], ["belge.txt"])
            self.assertEqual(issues, [])

    def test_bozuk_7z_raporlanir(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "bozuk.7z")
            with open(p, "wb") as fh:
                fh.write(R.SEVENZIP_MAGIC + b"cop")
            issues = []
            self.assertEqual(R._extract_archive_safely(p, os.path.join(d, "x"), issues=issues), [])
            self.assertEqual(issues, [("bozuk", "")])

    def test_dava_klasorunde_7z_ve_7z_imzali_udf_maskelenir(self):
        with tempfile.TemporaryDirectory() as d:
            case = os.path.join(d, "Dava")
            eyp_dir = os.path.join(case, "10-Talimat", "Ek03_gelen.eyp")
            os.makedirs(os.path.join(eyp_dir, "_rels"))
            arc = self._make_7z(d)
            import shutil
            shutil.copy(arc, os.path.join(eyp_dir, "(Ek 2)arsiv.7z"))
            shutil.copy(arc, os.path.join(case, "Ek09_arsiv.7z.udf"))
            with open(os.path.join(eyp_dir, "[Content_Types].xml"), "w") as fh:
                fh.write("<Types/>")
            with open(os.path.join(eyp_dir, "_rels", ".rels"), "w") as fh:
                fh.write("<Relationships/>")
            with open(os.path.join(eyp_dir, "PaketOzeti.xml"), "w") as fh:
                fh.write("<PaketOzeti/>")
            dest, st = R.export_isolated_clean_folder(case)
            outs = []
            for r, _, fs in os.walk(dest):
                for f in fs:
                    if f in ("belge.md", "belge.txt"):
                        outs.append(open(os.path.join(r, f), encoding="utf-8").read())
            self.assertEqual(len(outs), 2, "7z ve 7z imzalı .udf içindeki belge aktarılmalı")
            for o in outs:
                self.assertNotIn("10987654322", o)
                self.assertNotIn("0532 123 45 67", o)
            reasons = [r for _, r in st["unprocessed"]]
            self.assertFalse(any("desteklenmeyen" in r for r in reasons), reasons)
            self.assertFalse(any(r == "metin çıkarılamadı" for r in reasons), reasons)


class TestSessizMod(unittest.TestCase):
    def test_motor_varsayilani_sessiz(self):
        import inspect
        sig = inspect.signature(R.export_isolated_clean_folder)
        self.assertIs(sig.parameters["sessiz_mod"].default, True)

    def test_isci_baslatici_hatasiz(self):
        import uyap_redactor
        uyap_redactor._ocr_worker_init(False)  # hızlı modda hiçbir şey yapmaz

    def test_arayuz_varsayilan_acik_ve_motora_iletilir(self):
        try:
            import gui
            from unittest import mock
            app = gui.UyapRedactorApp()
        except Exception as e:
            self.skipTest(f"Tk yok: {e}")
        try:
            self.assertFalse(app.sessiz_mod_var.get())
            with tempfile.TemporaryDirectory() as d:
                with mock.patch.object(gui.UyapRedactor, "export_isolated_clean_folder",
                                       return_value=(d, {"md_transferred": 0, "unprocessed": []})) as m:
                    app.sessiz_mod_var.set(True)
                    app._worker(d)
                    self.assertIs(m.call_args.kwargs["sessiz_mod"], True)
                    app.sessiz_mod_var.set(False)
                    app._worker(d)
                    self.assertIs(m.call_args.kwargs["sessiz_mod"], False)
        finally:
            app.destroy()


class TestArayuzYerlesimKorumasi(unittest.TestCase):
    def test_stat_kart_degismeyen_secenegi_yeniden_uygulamaz(self):
        try:
            import tkinter as tk
            import gui
            root = tk.Tk()
        except Exception as e:  # ekran yoksa atla
            self.skipTest(f"Tk yok: {e}")
        try:
            card = gui.GlassStatCard(root, "Dosya (OCR)")
            card.pack()
            root.update()
            calls = []
            orig = card.lbl_val.config

            def spy(**kw):
                calls.append(kw)
                return orig(**kw)

            card.lbl_val.config = spy
            card.update_value("1594 (0 UDF, 0 Office, 93 OCR)")
            root.update()
            card._sync_val_wrap()
            root.update()
            n_settled = len(calls)
            for _ in range(3):
                card.update_value("1594 (0 UDF, 0 Office, 93 OCR)")
                card._sync_val_wrap()
                root.update()
            self.assertEqual(len(calls), n_settled, "durulduktan sonra aynı değer yeniden ayar üretmemeli")
            self.assertEqual(str(card.lbl_val.cget("width")), "1")
        finally:
            root.destroy()


class TestSayfaBazliIlerlemeVeEta(unittest.TestCase):
    def test_format_eta_tr(self):
        self.assertEqual(R._format_eta_tr(12.4), "12 sn")
        self.assertEqual(R._format_eta_tr(60), "1 dk")
        self.assertEqual(R._format_eta_tr(135), "2 dk 15 sn")
        self.assertEqual(R._format_eta_tr(3665), "1 sa 01 dk")

    def test_sayfa_bazli_ilerleme_ve_gui_log_azaltma(self):
        try:
            import gui
            from unittest import mock
            app = gui.UyapRedactorApp()
        except Exception as e:
            self.skipTest(f"Tk yok: {e}")
        try:
            with tempfile.TemporaryDirectory() as d:
                def fake_export(src, progress_cb=None, **_kw):
                    st = {
                        "md_transferred": 1, "ocr_converted": 0, "udf_converted": 0,
                        "office_converted": 0, "index_synced": 1, "total": 0, "unprocessed": [],
                        "processed_items": 0, "total_work": 0,
                        "ocr_pages_done": 0, "ocr_pages_total": 100, "ocr_eta_seconds": 30.0,
                    }
                    if progress_cb:
                        for done in (1, 2, 3, 15, 50, 100):
                            st["ocr_pages_done"] = done
                            progress_cb("sync", f"Ön tarama (OCR): {done}/100 sayfa (%{done})", dict(st))
                        progress_cb("sync", "İndeks güncellendi", dict(st))
                    return d, st

                with mock.patch.object(gui.UyapRedactor, "export_isolated_clean_folder", side_effect=fake_export):
                    app._worker(d)

                msgs = []
                while not app.msg_queue.empty():
                    msgs.append(app.msg_queue.get_nowait())
                prog_msgs = [p for k, p in msgs if k == "progress"]
                self.assertIn((15, 100), prog_msgs)
                self.assertIn((100, 100), prog_msgs)
                prescan_logs = [p for k, p in msgs if k == "log" and "[ÖN TARAMA]" in p]
                # 1,2,3 aynı %0 diliminde: yalnız ilk (1), %10 (15), %50 (50) ve %100 (100) loglanır
                self.assertLessEqual(len(prescan_logs), 4)
                sync_logs = [p for k, p in msgs if k == "log" and "[İNDEKS SENKRON]" in p]
                self.assertEqual(len(sync_logs), 1)
        finally:
            app.destroy()


class TestNsDataVeSayfaTekillestirme(unittest.TestCase):
    def test_nsdata_png_ocr_dosya_yoluyla_birebir_ve_mock_fallback(self):
        if not R._has_nsdata():
            self.skipTest("Vision/NSData yok")
        from PIL import Image, ImageDraw
        from unittest import mock

        im = Image.new("RGB", (640, 140), "white")
        draw = ImageDraw.Draw(im)
        draw.text((24, 50), "DAVACI Ahmet Yilmaz TCKN 10987654322", fill="black")
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "ornek.png")
            im.save(p, "PNG")
            ok_f, lines_f = R._vision_ocr_image(p)
            ok_m, lines_m = R._vision_ocr_png_bytes(R._pil_to_png_bytes(im))
            self.assertEqual((ok_f, lines_f), (ok_m, lines_m))
            self.assertTrue(ok_m and lines_m)

            with mock.patch.object(R, "_vision_ocr_image", return_value=(True, ["MOCKED_OK"])) as m_vis:
                ok_p, lines_p = R._ocr_image_with_retry(None, d, tag="t", pil_image=im)
                # pil_image verildiğinde mock altında _vision_ocr_image veya güvenli fallback çalışır;
                # en önemlisi PDF mocklandığında dosya yoluna düşülmesidir:
                self.assertIsNotNone(ok_p)
                m_vis.assert_not_called()

    def test_sayfa_bazli_pdf_tekillestirme_ve_bos_bt_et_uyumu(self):
        import fitz
        from PIL import Image, ImageDraw
        import io
        from unittest import mock

        tckn_ok = _tckn("109876543")
        im = Image.new("RGB", (640, 180), "white")
        draw = ImageDraw.Draw(im)
        draw.text((20, 60), f"DAVACI Mehmet Kaya TCKN {tckn_ok}", fill="black")
        buf = io.BytesIO()
        im.save(buf, format="PNG")
        png_b = buf.getvalue()

        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "Dava")
            os.makedirs(src)
            p1 = os.path.join(src, "bir.pdf")
            p2 = os.path.join(src, "iki.pdf")
            for idx, pdf_p in enumerate((p1, p2)):
                doc = fitz.open()
                pg = doc.new_page(width=595, height=842)
                pg.insert_image(fitz.Rect(40, 40, 555, 220), stream=png_b)
                if idx == 1:
                    # Boş BT..ET konum bloğu eklendiğinde de aynı saf görsel anahtarı üretilmeli
                    doc.set_metadata({"title": "Farklı kapsayıcı"})
                doc.save(pdf_p)
                doc.close()

            # Anahtarın saf-BT..ET akışında da eşleştiğini doğrula
            rc_with_bt = b"q\nq 515 0 0 180 40 622 cm /img0 Do Q\nQ\nq\nBT\n0 842 Td\n0 -842 Td\nET\nQ\n"
            self.assertIsNotNone(R._PURE_IMG_CONTENT_RE.match(rc_with_bt))

            d1 = fitz.open(p1)
            d2 = fitz.open(p2)
            k1 = R._pdf_pure_scan_page_key(d1, d1[0], "")
            k2 = R._pdf_pure_scan_page_key(d2, d2[0], "")
            d1.close()
            d2.close()
            self.assertIsNotNone(k1)
            self.assertEqual(k1, k2)

            if R._has_nsdata():
                # 2 farklı PDF kapsayıcısı aynı sayfayı sarıyor -> tek sayfa görevi üretilmeli
                out_dir, st = R.export_isolated_clean_folder(src, sessiz_mod=False)
                self.assertEqual(st["ocr_pages_total"], 1)
                self.assertEqual(st["ocr_pages_done"], 1)
                self.assertEqual(st["ocr_converted"], 2)
                t_a = open(os.path.join(out_dir, "bir.md"), encoding="utf-8").read().split("\n", 1)[1]
                t_b = open(os.path.join(out_dir, "iki.md"), encoding="utf-8").read().split("\n", 1)[1]
                self.assertEqual(t_a, t_b)
                self.assertNotIn(tckn_ok, t_a)

    def test_parcali_pdf_ve_tiff_birlestirme_birebir_ayni(self):
        if not R._has_nsdata():
            self.skipTest("Vision/NSData yok")
        import fitz
        from PIL import Image, ImageDraw
        import io
        import uyap_redactor

        with tempfile.TemporaryDirectory() as d:
            pdf_p = os.path.join(d, "coklu.pdf")
            doc = fitz.open()
            for pno in range(5):
                pg = doc.new_page(width=595, height=842)
                im = Image.new("RGB", (500, 120), "white")
                ImageDraw.Draw(im).text((20, 40), f"Sayfa {pno + 1} Belge Metni", fill="black")
                b = io.BytesIO()
                im.save(b, format="PNG")
                pg.insert_image(fitz.Rect(40, 40, 540, 160), stream=b.getvalue())
            doc.save(pdf_p)
            doc.close()

            direct_pdf = R.extract_pdf_raw(pdf_p)
            gs = {"ocr_pages_done": 0, "ocr_pages_total": 0, "ocr_eta_seconds": None}
            batch_pdf = R._run_parallel_ocr_batch(
                [(pdf_p, "coklu.pdf")],
                ocr_cache_dir=None,
                max_io_workers=2,
                max_ocr_workers=2,
                max_ocr_procs=2,
                sessiz_mod=True,
                methods_mocked=False,
                grand_stats=gs,
                progress_cb=None,
            )[0]
            self.assertEqual(direct_pdf, batch_pdf)

            # Çok kareli TIFF
            tiff_p = os.path.join(d, "coklu.tif")
            frames = []
            for pno in range(5):
                im = Image.new("RGB", (500, 120), "white")
                ImageDraw.Draw(im).text((20, 40), f"Kare {pno + 1} Tutanak", fill="black")
                frames.append(im)
            frames[0].save(tiff_p, save_all=True, append_images=frames[1:])

            direct_tiff = R.extract_image_raw(tiff_p)
            batch_tiff = R._run_parallel_ocr_batch(
                [(tiff_p, "coklu.tif")],
                ocr_cache_dir=None,
                max_io_workers=2,
                max_ocr_workers=2,
                max_ocr_procs=2,
                sessiz_mod=True,
                methods_mocked=False,
                grand_stats=gs,
                progress_cb=None,
            )[0]
            self.assertEqual(direct_tiff, batch_tiff)

    def test_bayt_ayni_arsiv_kopyalari_ayni_cikti_uretir(self):
        import zipfile
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "Dava")
            os.makedirs(src)
            for name in ("a.zip", "b.zip"):
                with zipfile.ZipFile(os.path.join(src, name), "w") as zf:
                    zf.writestr("tutanak.txt", "DAVACI: Ahmet Yilmaz\nTCKN: 10987654322\n".encode("utf-8"))
            out_dir, st = R.export_isolated_clean_folder(src, sessiz_mod=True)
            self.assertEqual(st["archive_count"], 2)
            o_a = open(os.path.join(out_dir, "a (ZIP)", "tutanak.txt"), encoding="utf-8").read()
            o_b = open(os.path.join(out_dir, "b (ZIP)", "tutanak.txt"), encoding="utf-8").read()
            self.assertEqual(o_a, o_b)
            self.assertNotIn("10987654322", o_a)


if __name__ == "__main__":
    unittest.main()
