"""Exercise the actual shell launcher without GPU, microphone or a model server."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1]/'scripts/tony'


class TonyLauncherTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.python = Path(self.temp.name)/'python'
        self.python.write_text('''#!/bin/sh
if [ "$1" = "-c" ]; then
  echo "AUDIO_IMPORT_ATTEMPT" >&2
  exit 1
fi
echo "TEXT_MODULE_STARTED:$*"
''')
        self.python.chmod(0o755)
        self.env = {**os.environ,'TONY_PYTHON':str(self.python)}
        self.env.pop('TONY_MODULE',None)

    def run_launcher(self,*args,env=None):
        return subprocess.run(['bash',str(SCRIPT),*args],env=env or self.env,
                              capture_output=True,text=True,timeout=10)

    def test_text_chat_skips_audio_imports(self):
        result = self.run_launcher('--text','--backend','openjarvis')
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn('TEXT_MODULE_STARTED',result.stdout)
        self.assertNotIn('AUDIO_IMPORT_ATTEMPT',result.stderr)

    def test_spoken_text_and_microphone_still_require_audio(self):
        for args in (('--text','--speak'),()):
            result = self.run_launcher('--backend','openjarvis',*args)
            self.assertEqual(result.returncode,2)
            self.assertIn('audio dependencies',result.stderr)
            self.assertNotIn('TEXT_MODULE_STARTED',result.stdout)

    def test_help_uses_real_python_without_audio_or_model(self):
        result = self.run_launcher('--help',env={**self.env,'TONY_PYTHON':sys.executable})
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn('--backend',result.stdout)
        self.assertIn('openjarvis',result.stdout)

    def test_custom_training_module_does_not_bypass_audio_gate(self):
        result = self.run_launcher('--text','--backend','openjarvis',
                                   env={**self.env,'TONY_MODULE':'josue.voice.train'})
        self.assertEqual(result.returncode,2)


if __name__ == '__main__': unittest.main()
