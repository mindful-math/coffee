"""One command interface for catalog refreshes, imports, reports and review."""

from coffee_economics.paths import REPORTS, ROOT

import argparse
import importlib
import os
from pathlib import Path
import subprocess
import sys


COMMANDS = {
    'weekly': ('weekly', 'main', 'Fetch catalogs and update reports and the local site'),
    'test': ('test_roaster', 'main', 'Check or import roaster URLs'),
    'scrape': ('scrape', 'run_scraper', 'Fetch catalog snapshots only'),
    'audit': ('audit_catalogue', 'main', 'Audit the exported site without network requests'),
    'locations': ('roaster_locations', 'main', 'Resolve missing roaster coordinates'),
    'triage': ('triage', 'main', 'Review saved issues and record corrections'),
    'collect-loffee': ('loffee', 'main', 'Collect public US roaster leads from Loffee Labs'),
    'collect-directory': ('coffeebeaned', 'main', 'Collect the CoffeeBeaned directory'),
    'check-directory': ('directory_import', 'main', 'Check saved directory leads and optionally integrate'),
}
EXTRAS = {
    'import-loffee': 'Collect Loffee Labs US leads, check missing storefronts and integrate',
    'import-directory': 'Collect CoffeeBeaned, check new leads and update the local site',
    'triage-ui': 'Open the local Streamlit review desk',
    'dashboard': 'Open the local Streamlit preference feed',
    'check': 'Run the offline Python regression suite',
}


def invoke(module, function, arguments):
    previous = sys.argv
    command = next((name for name, entry in COMMANDS.items() if entry[0] == module), module)
    sys.argv = [f'coffee {command}', *arguments]
    try:
        return getattr(importlib.import_module(f'coffee_economics.{module}'), function)() or 0
    finally:
        sys.argv = previous


def main(argv=None):
    arguments = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(prog='coffee', description=__doc__,
        epilog='Use ./coffee COMMAND --help for command options. Paths you supply are relative to your current directory.')
    subparsers = parser.add_subparsers(dest='command')
    for name, description in {**{k:v[2] for k,v in COMMANDS.items()}, **EXTRAS}.items():
        subparsers.add_parser(name, help=description, add_help=False)
    if not arguments or arguments[0] in {'-h', '--help'}:
        parser.print_help()
        return 0
    command, *extra = arguments
    if command in COMMANDS:
        module, function, _ = COMMANDS[command]
        return invoke(module, function, extra)
    if command not in EXTRAS:
        parser.error(f'unknown command: {command}')
    environment = dict(os.environ)
    environment['PYTHONPATH'] = str(ROOT) + os.pathsep + environment.get('PYTHONPATH', '')
    if command == 'check':
        return subprocess.call([sys.executable, '-m', 'unittest', 'discover', '-s', str(ROOT/'tests'), '-v', *extra], env=environment)
    if command == 'import-loffee':
        if '-h' not in extra and '--help' not in extra:
            result = invoke('loffee','main',[])
            if result:return result
        return invoke('directory_import','main',[str(REPORTS/'loffeelabs/directory.json'),
            '--output',str(REPORTS/'loffeelabs/checks'),'--integrate',*extra])
    if command == 'import-directory':
        if '-h' not in extra and '--help' not in extra:
            result = invoke('coffeebeaned', 'main', [])
            if result:
                return result
        return invoke('directory_import', 'main', [str(REPORTS/'coffeebeaned/directory.json'), '--integrate', *extra])
    application = 'triage_app.py' if command == 'triage-ui' else 'app.py'
    if '-h' in extra or '--help' in extra:
        return subprocess.call([sys.executable, '-m', 'streamlit', 'run', '--help'], env=environment)
    options = ['--server.address', '127.0.0.1', '--server.port',
        os.environ.get('COFFEE_TRIAGE_PORT', '8502') if command == 'triage-ui' else '8501',
        '--browser.gatherUsageStats', 'false']
    if command == 'triage-ui':
        options += ['--server.headless', 'false', '--theme.base', 'light', '--theme.primaryColor', '#1a1a18',
            '--theme.backgroundColor', '#faf9f6', '--theme.secondaryBackgroundColor', '#f2f1ed',
            '--theme.textColor', '#1a1a18', '--theme.borderColor', '#d8d8d0',
            '--theme.font', 'Work Sans:https://fonts.googleapis.com/css2?family=Work+Sans:ital,wght@0,400;0,500;0,600;1,400;1,500&display=swap',
            '--theme.baseRadius', '3px', '--theme.buttonRadius', '3px']
    return subprocess.call([sys.executable, '-m', 'streamlit', 'run', str(Path(__file__).parent/'ui'/application), *options, *extra], env=environment)
