import csv
import os
import tempfile
import unittest

from file_detector import detect_file_structure
from gazetteer_polygon import (
    classify_locality_genericity,
    resolve_dwc_hierarchy_and_uncertainty,
    _polygon_area_m2,
)
from geo_conversion import safe_float
from leaflet_map import build_leaflet_html


class RevisionTests(unittest.TestCase):
    def test_detect_cp1252_semicolon(self):
        fd, path = tempfile.mkstemp(suffix=".csv")
        os.close(fd)
        try:
            with open(path, "wb") as fh:
                fh.write("occurrenceID;locality;stateProvince\r\n1;Peñón;Asturias\r\n".encode("cp1252"))
            info = detect_file_structure(path)
            self.assertEqual(info["encoding"], "cp1252")
            self.assertEqual(info["delimiter"], ";")
            self.assertTrue(info["has_header"])
            self.assertEqual(info["columns"], 3)
        finally:
            os.unlink(path)

    def test_detect_utf8_bom_tab(self):
        fd, path = tempfile.mkstemp(suffix=".tsv")
        os.close(fd)
        try:
            with open(path, "wb") as fh:
                fh.write("\ufeffoccurrenceID\tlocality\n1\tTanes\n".encode("utf-8"))
            info = detect_file_structure(path)
            self.assertEqual(info["encoding"], "utf-8-sig")
            self.assertEqual(info["delimiter"], "\t")
        finally:
            os.unlink(path)

    def test_short_toponyms_are_specific(self):
        for name in ("Tamón", "Tanes", "Noreña"):
            self.assertEqual(classify_locality_genericity(name)[0], "SPECIFIC")

    def test_numeric_backticks(self):
        self.assertAlmostEqual(safe_float("`43.5290889717703`"), 43.5290889717703)

    def test_hierarchy_uses_only_geographic_context_and_radius(self):
        queries = []
        polygon = [(43.2, -5.41), (43.2, -5.39), (43.21, -5.39), (43.21, -5.41)]

        def provider(name, context_parts=None):
            queries.append((name, context_parts or []))
            if name == "Tanes":
                return {"coords": polygon, "label_lat": 43.205, "label_lon": -5.4, "source": "TEST"}
            return None

        result = resolve_dwc_hierarchy_and_uncertainty(
            {"verbatimLocality": "Tanes", "locality": "Tanes", "municipality": "Caso",
             "stateProvince": "Asturias", "verbatimElevation": "515", "locationRemarks": "junto a carretera"},
            43.2066, -5.4001, 15, polygon_provider=provider,
        )
        self.assertEqual(queries[0][0], "Tanes")
        self.assertNotIn("515", queries[0][1])
        self.assertNotIn("junto a carretera", queries[0][1])
        self.assertEqual(result["match_level"], "verbatimLocality")
        self.assertGreater(result["uncertainty_m"], 0)
        self.assertGreater(result["polygon_area_m2"], 0)

    def test_leaflet_single_record_shows_original_new_and_metadata(self):
        rec = {
            "id": "occ-001", "original_lat": 43.5, "original_lon": -5.8,
            "original_uncertainty_m": 12, "new_lat": 43.51, "new_lon": -5.81,
            "new_uncertainty_m": 250, "attributes": {"locality": "Tamón", "municipality": "Corvera"},
            "protocol": "Prueba", "match_name": "Tamón", "polygon": [],
        }
        page = build_leaflet_html([rec], "Prueba")
        self.assertIn('Coordenadas originales (azul)', page)
        self.assertIn('Coordenadas nuevas (rojo)', page)
        self.assertIn('original_uncertainty_m', page)
        self.assertIn('occ-001', page)
        self.assertIn('Tamón', page)


if __name__ == "__main__":
    unittest.main()
