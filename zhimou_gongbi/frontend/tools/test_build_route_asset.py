"""Source extraction contract tests; no business database or model calls."""
import importlib.util
from pathlib import Path
import unittest
import tempfile
import subprocess
import sys

spec = importlib.util.spec_from_file_location("route_asset", Path(__file__).with_name("build-route-asset.py"))
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def kml(names=("main",), coordinate="3.98,6.43,0 4.01,6.64,0", label="CHK8+700"):
    features = "".join(f"<Placemark><name>{n}</name><LineString><coordinates>{coordinate}</coordinates></LineString></Placemark>" for n in names)
    return (f'<kml xmlns="http://www.opengis.net/kml/2.2"><Document>{features}'
            f'<Placemark><name>{label}</name><Point><coordinates>3.99,6.50,0</coordinates></Point></Placemark>'
            '</Document></kml>').encode()


class SourceContract(unittest.TestCase):
    def extract(self, data):
        return module.extract(data, source_name="test.kml", alignment_name="main", title="Test")

    def test_explicit_selector_preserves_direction_and_original_points(self):
        result = self.extract(kml())
        self.assertEqual(result, self.extract(kml()))
        points = result["paths"][0]["points"]
        self.assertEqual(len(points), 2)
        self.assertLess(points[0][0], points[1][0])
        self.assertLess(points[0][1], points[1][1])
        self.assertEqual(result["markers"][0]["chainage_m"], 8700)
        self.assertEqual(result["extraction"]["model_calls"], 0)

    def test_never_guesses_or_silently_merges_selectors(self):
        for data in (kml(("other",)), kml(("main", "main"))):
            with self.assertRaises(ValueError):
                self.extract(data)

    def test_invalid_coordinates_and_large_extent_rejected(self):
        for coordinate in ("nan,6,0 4,7,0", "181,6,0 4,7,0", "4,6,nan 4,7,0", "4,6,0", "4,6,0,0 4,7,0", "4,6,0 4,8,0"):
            with self.assertRaises(ValueError):
                self.extract(kml(coordinate=coordinate))

    def test_branch_labels_not_inferred_as_mainline_station(self):
        self.assertIsNone(module.chainage("ACH0+730 Epe Interchange Bridge"))
        self.assertIsNone(module.chainage("CH8+700(underpass)"))
        self.assertEqual(module.chainage("CHK0+000"), 0)
        self.assertEqual(module.chainage("CHK24+219.750"), 24219.75)
        self.assertEqual(self.extract(kml(label="BP"))["markers"], [])

    def test_other_folder_points_cannot_mix_with_selected_version(self):
        data = ('<kml xmlns="http://www.opengis.net/kml/2.2"><Document>'
                '<Folder><name>A</name><Placemark><name>main</name><LineString><coordinates>3.98,6.43 4.01,6.64</coordinates></LineString></Placemark>'
                '<Placemark><name>CHK1</name><Point><coordinates>3.99,6.50</coordinates></Point></Placemark></Folder>'
                '<Folder><name>B</name><Placemark><name>CHK9</name><Point><coordinates>3.99,6.50</coordinates></Point></Placemark></Folder>'
                '</Document></kml>').encode()
        self.assertEqual([m['name'] for m in self.extract(data)['markers']], ['CHK1'])

    def test_explicit_layer_and_sibling_points_with_structures(self):
        data = ('<kml xmlns="http://www.opengis.net/kml/2.2"><Document><Folder><name>version A</name>'
                '<Folder><name>Line Features</name><Placemark><description>ZHIX</description><Style><LineStyle><color>ff0000ff</color></LineStyle></Style>'
                '<LineString><coordinates>3.98,6.43 4.01,6.64</coordinates></LineString></Placemark>'
                '<Placemark><description>SPX</description><LineString><coordinates>3.98,6.43 4.01,6.64</coordinates></LineString></Placemark></Folder>'
                '<Folder><name>Point Features</name><Placemark><name>CH7+260 No. 1-Lagoon Bridge</name><Point><coordinates>3.99,6.50</coordinates></Point></Placemark></Folder>'
                '</Folder><Folder><name>version B</name><Folder><name>Point Features</name><Placemark><name>CH9</name><Point><coordinates>3.99,6.50</coordinates></Point></Placemark></Folder></Folder>'
                '</Document></kml>').encode()
        result = module.extract_layers(data, source_name='test.kml', title='Test')
        self.assertEqual(len(result['paths']), 1)
        self.assertEqual(len(result['markers']), 1)
        self.assertEqual(result['markers'][0]['kind'], 'structure')
        self.assertEqual(result['markers'][0]['chainage_m'], 7260)
        with self.assertRaises(ValueError):
            module.extract_layers(data.replace(b'Point Features', b'other'), source_name='test.kml', title='Test')

    def test_cli_same_input_output_preserves_original_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'source.kml'
            source.write_bytes(kml())
            result = subprocess.run([sys.executable, str(Path(__file__).with_name('build-route-asset.py')),
                                     str(source), str(source), '--alignment-name', 'main', '--title', 'Test'], capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(source.read_bytes(), kml())


if __name__ == "__main__":
    unittest.main()
