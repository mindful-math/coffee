import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

import pandas as pd

from coffee_economics.catalogue_data import unpack_payload
from coffee_economics.paths import ROOT, SITE
from coffee_economics.scrape import save_snapshot
from test_publish import offer


class CommandPathsTests(unittest.TestCase):
    def run_command(self, command, cwd, *arguments):
        result = subprocess.run([str(ROOT/command), *arguments], cwd=cwd,
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def test_commands_and_compatibility_launchers_work_from_another_directory(self):
        with TemporaryDirectory() as directory:
            for command, arguments in [
                ('coffee', ['weekly','--help']), ('coffee', ['test','--help']),
                ('coffee', ['import-directory','--help']),
                ('coffee', ['collect-directory','--help']), ('coffee', ['check-directory','--help']),
                ('weekly.sh', ['--help']), ('test', ['--help']), ('test.sh', ['--help']),
                ('scripts/scrape.sh', ['--help']), ('scripts/locations.sh', ['--help']),
                ('scripts/audit-catalogue', ['--help']), ('scripts/triage', ['--help']),
                ('scripts/import-coffeebeaned', ['--help']),
                ('scripts/triage-ui', ['--help']), ('scripts/triage-ui.command', ['--help']),
                ('scripts/visualize.sh', ['--help']),
            ]:
                with self.subTest(command=command, arguments=arguments):
                    self.run_command(command, directory, *arguments)
        self.assertEqual(SITE, ROOT.parent/'mindful-math/coffee')

    def test_relative_inputs_and_site_exports_stay_relative_to_caller(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root/'registry.json').write_text(json.dumps([{'name':'A','url':'https://a.test','country':'US'}]))
            (root/'prefs.txt').write_text('')
            site = root/'site'; site.mkdir()
            (site/'index.html').write_text('Coffee')
            (site/'config.json').write_text(json.dumps({'site_url':'https://example.test/coffee/'}))
            source = save_snapshot(pd.DataFrame([offer()]), [{'roaster':'A','status':'ok'}], root/'data')
            self.run_command('coffee', root, 'weekly', '--from-csv', str(source.relative_to(root)),
                             '--data-dir', 'data', '--output-dir', 'output', '--roasters', 'registry.json',
                             '--prefs', 'prefs.txt', '--site-dir', 'site')
            payload = unpack_payload(json.loads((site/'data.json').read_text()))
            self.assertEqual(len(payload['offers']), 1)
            self.assertEqual(payload['offers'][0]['bag_price'], 18)
            self.assertEqual(payload['offers'][0]['date_fetched'], offer()['Fetched At'])
            self.assertTrue((root/'output/latest.md').is_file())
            self.assertEqual((site/'table.csv').read_bytes(), (root/'output/table.csv').read_bytes())

    def test_importer_keeps_relative_registry_and_review_paths(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root/'shops.json').write_text('[]')
            result = subprocess.run([str(ROOT/'test'), 'http://a.test', '--check-only',
                                     '--roasters', 'shops.json', '--output-dir', 'review'],
                                    cwd=root, capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 1)
            report = json.loads((root/'review/test-results.json').read_text())
            self.assertIn('HTTPS', report[0]['error'])
            self.assertEqual((root/'shops.json').read_text(), '[]')
