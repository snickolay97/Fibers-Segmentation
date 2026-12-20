"""Keep the operator guide, agent workflow, help and supported runtimes consistent."""

import ast
from pathlib import Path
import re
import unittest

from src.default_settings import DEFAULTS_VERSION
from src.desktop.help_center import (MEASUREMENT_NOTES, METADATA_NOTES, MODEL_NOTES, OWNERSHIP_NOTES,
                                     STORAGE_NOTES, TOPICS, WORKFLOW_NOTES)
from src.desktop.i18n import tr
from src.desktop.main_window import _PAGE_TITLES


ROOT = Path(__file__).resolve().parents[1]


def read(name):
    return (ROOT / name).read_text(encoding='utf-8')


def pins(name):
    return {key.lower(): value for key, value in
            re.findall(r'^([\w-]+)==(\S+)$', read(name), re.M)}


class DocumentationContractTests(unittest.TestCase):
    def test_catalog_project_switches_and_page_order(self):
        for file, phrase in [('README.md', 'version {} catalog'),
                             ('README_RU.md', 'каталога версии {}')]:
            manual = read(file)
            self.assertIn(phrase.format(DEFAULTS_VERSION), manual)
            self.assertIn('app.py --project', manual)
            self.assertIn('launch_app.ps1 -ProjectFile', manual)
        self.assertIn('[string]$ProjectFile', read('launch_app.ps1'))
        self.assertIn("add_argument('--project'", read('app.py'))
        pages = [tr(title, language='en') for title in _PAGE_TITLES]
        self.assertIn(' → '.join(pages), read('docs/agents/application.md'))
        tree = ast.parse(read('src/desktop/main_window.py'))
        calls = sorted((node.lineno, ast.unparse(node.args[0])) for node in ast.walk(tree)
                       if isinstance(node, ast.Call) and ast.unparse(node.func) == 'self.pages.addWidget')
        self.assertEqual([widget for _, widget in calls], [
            'self._sources_page()', 'self._prepare_page()', 'self._tiles_page()',
            'self.objects_page', 'self.analytics', 'self.model_evaluation', 'self.soloimage'])

    def test_guides_have_a_single_title_and_nested_sections(self):
        for file in [*ROOT.glob('*.md'), *(ROOT / 'docs/agents').glob('*.md')]:
            with self.subTest(file=file.name):
                text = file.read_text(encoding='utf-8')
                self.assertNotIn('\ufffd', text)
                levels = []
                fence = None
                for line in text.splitlines():
                    marker = re.match(r'^\s*(`{3,}|~{3,})', line)
                    if marker:
                        if not fence:
                            fence = marker[1]
                        elif line.strip().startswith(fence):
                            fence = None
                    elif not fence and (heading := re.match(r'^(#{1,6})\s+\S', line)):
                        levels.append(len(heading[1]))
                self.assertIsNone(fence)
                self.assertEqual(levels[:1], [1])
                self.assertEqual(levels.count(1), 1)
                for previous, current in zip(levels[:-1], levels[1:], strict=True):
                    self.assertLessEqual(current, previous + 1)

    def test_agents_local_links_and_anchors(self):
        for file in [*ROOT.glob('*.md'), *(ROOT / 'docs/agents').glob('*.md')]:
            for link in re.findall(r'\]\(([^)]+)\)', file.read_text(encoding='utf-8')):
                path, _, anchor = link.partition('#')
                if '://' in path:
                    continue
                target = (file.parent / path).resolve() if path else file
                # Presentation and archive material is local to the owner's workspace.
                if not target.is_relative_to(ROOT) or target.is_relative_to(ROOT / 'Archive'):
                    continue
                self.assertTrue(target.exists(), (file, link))
                if anchor:
                    headings = re.findall('^#+ (.+)$', target.read_text(encoding='utf-8'), re.M)
                    self.assertIn(anchor, [h.lower().replace(' ', '-') for h in headings], (file, link))

    def test_safety_guidance_is_visible_in_each_language(self):
        for notes in (OWNERSHIP_NOTES, MEASUREMENT_NOTES, STORAGE_NOTES, MODEL_NOTES, WORKFLOW_NOTES, METADATA_NOTES):
            for key, texts in notes.items():
                self.assertIn(texts[0], TOPICS[key]['paragraphs'])
                self.assertEqual(len(set(texts)), 3, key)
                for language, expected in zip(('en', 'ru', 'he'), texts, strict=True):
                    self.assertTrue(expected.strip())
                    self.assertEqual(tr(texts[0], language=language), expected)

    def test_worker_pins_match_installers_and_reference(self):
        common = pins('tools/sam-requirements-common.txt')
        self.assertEqual(common['pillow'], pins('requirements.txt')['pillow'])
        self.assertGreaterEqual(int(common['pillow'].split('.')[0]), 13)
        for device, suffix in [('cpu', ''), ('cuda', '-cuda')]:
            lock = pins(f'tools/sam-tested-lock-{device}-win-py311.txt')
            wheels = pins(f'tools/sam-requirements{suffix}.txt')
            for name, version in (common | wheels).items():
                self.assertEqual(lock[name], version, (name, device))
            for name in ('torch', 'torchvision'):
                self.assertIn(f'{name}=={wheels[name]}', read('tools/install_sam.ps1'))
                if device == 'cuda':
                    self.assertIn(f'{name}=={wheels[name]}', read('tools/install_sam3.ps1'))
            pair = f"PyTorch {wheels['torch'].split('+')[0]} / torchvision {wheels['torchvision'].split('+')[0]}"
            for file in ('README.md', 'README_RU.md', 'src/desktop/training_help.py'):
                self.assertIn(pair, read(file))
