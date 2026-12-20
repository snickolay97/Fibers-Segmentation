"""Run installer preflight fragments with optimization and synthetic dependencies."""
from pathlib import Path
import re
import subprocess
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]


class InstallerCheckTests(unittest.TestCase):
    def check_fragment(self, marker, setup, good, bad, *, count=1):
        fragments = []
        for file in ('install_sam.ps1', 'install_segmentation_training.ps1'):
            source = (ROOT / 'tools' / file).read_text(encoding='utf-8-sig')
            fragments.extend(code for code in re.findall(r' -c "([^"]+)"', source) if marker in code)
        self.assertEqual(len(fragments), count)
        for fragment in fragments:
            for valid, value in ((True, good), (False, bad)):
                code = 'import sys, types\n' + setup.replace('VALUE', value) + '\n' + fragment
                result = subprocess.run(  # noqa: S603 - Fixed interpreter, local installer checks and literal fixtures.
                    [sys.executable, '-I', '-O', '-c', code, 'cpu'], capture_output=True, timeout=15)
                self.assertEqual(result.returncode == 0, valid, result.stderr)

    def test_both_python_checks_reject_wrong_version_when_optimized(self):
        self.check_fragment('version_info', 'sys.version_info = VALUE', '(3,11)', '(3,10)', count=2)

    def test_sam_registry_requires_every_variant_when_optimized(self):
        self.check_fragment('sam_model_registry',
                            "sys.modules['segment_anything'] = types.SimpleNamespace("
                            "SamPredictor=object, sam_model_registry=dict.fromkeys(VALUE))",
                            "['vit_b','vit_l','vit_h']", "['vit_b','vit_l']")

    def test_backward_check_rejects_wrong_gradient_when_optimized(self):
        self.check_fragment('x.grad', """
class Tensor:
    device = 'cpu'
    grad = types.SimpleNamespace(device='cpu', item=lambda: VALUE)
    def square(self): return self
    def sum(self): return self
    def backward(self): pass
sys.modules['torch'] = types.SimpleNamespace(tensor=lambda *a, **kw: Tensor())
sys.modules['segment_anything.modeling'] = types.SimpleNamespace(MaskDecoder=object)
""", '4', '3')

    def test_lint_exceptions_explain_their_purpose_inline(self):
        missing = []
        for folder in ('src', 'tools'):
            for path in (ROOT / folder).rglob('*.py'):
                for number, line in enumerate(path.read_text(encoding='utf-8-sig').splitlines(), 1):
                    if re.search(r'# noqa:\s*[A-Z0-9, ]+$', line):
                        missing.append((path.relative_to(ROOT), number))
        self.assertFalse(missing, missing)
