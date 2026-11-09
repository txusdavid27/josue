import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest
from contextlib import closing
from unittest.mock import Mock,patch

from josue import backup
from josue import openjarvis_bridge as bridge
from josue.voice.brain import Brain


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base/'project'; self.root.mkdir()
        subprocess.run(['git','init',str(self.root)],check=True,capture_output=True)
        (self.root/'hello.txt').write_text('preserve this')
        (self.root/'.env').write_text('NEVER_INCLUDE=secret')
        subprocess.run(['git','-C',str(self.root),'add','hello.txt'],check=True,capture_output=True)
        subprocess.run(['git','-C',str(self.root),'-c','user.name=Test','-c','user.email=test@example.invalid',
                        'commit','-m','fixture'],check=True,capture_output=True)

    def test_round_trip_and_consistent_sqlite(self):
        db = self.base/'memory.sqlite3'
        with closing(sqlite3.connect(db)) as connection:
            connection.execute('CREATE TABLE events (value TEXT)')
            connection.execute("INSERT INTO events VALUES ('saved')"); connection.commit()
        receipt = backup.create(self.root,self.base/'store',self.base/'keys',db)
        self.assertEqual(receipt['status'],'verified')
        self.assertTrue(receipt['sqlite_verified'])
        self.assertEqual(backup.verify(receipt['folder'],receipt['key_file'])['restored_files'],3)
        self.assertEqual(Path(receipt['key_file']).stat().st_mode & 0o777,0o600)

    def test_ciphertext_tamper_rejected_before_decryption(self):
        receipt = backup.create(self.root,self.base/'store',self.base/'keys')
        file = Path(receipt['folder'])/'snapshot.enc'
        raw = bytearray(file.read_bytes()); raw[-1] ^= 1; file.write_bytes(raw)
        with patch.object(backup,'openssl') as decrypt, self.assertRaisesRegex(ValueError,'integrity'):
            backup.verify(receipt['folder'],receipt['key_file'])
        decrypt.assert_not_called()

    def test_store_keys_and_symlinks_excluded(self):
        (self.root/'link').symlink_to(self.root/'hello.txt')
        self.assertEqual([p.name for p in backup.selected(self.root)],['hello.txt'])
        with self.assertRaises(ValueError):
            backup.create(self.root,self.root/'store',self.base/'keys')

    def test_restore_to_new_destination_and_refuse_overwrite(self):
        receipt = backup.create(self.root,self.base/'store',self.base/'keys')
        target = self.base/'recovered'
        backup.verify(receipt['folder'],receipt['key_file'],target)
        self.assertEqual((target/'project/hello.txt').read_text(),'preserve this')
        with self.assertRaises(ValueError):
            backup.verify(receipt['folder'],receipt['key_file'],target)


class BridgeTests(unittest.TestCase):
    def test_remote_endpoints_and_outbound_connections_rejected(self):
        for url in ('https://example.com','http://10.0.0.1','http://user:pass@localhost'):
            with self.assertRaises(ValueError): bridge.require_local(url)
        with self.assertRaises(PermissionError): bridge.offline_audit('socket.connect',(None,('8.8.8.8',443)))
        bridge.offline_audit('socket.connect',(None,('127.0.0.1',8765)))

    def test_tools_unknown_endpoints_and_token_budget_rejected(self):
        base = dict(messages=[dict(role='user',content='Hola')],max_tokens=120)
        for extra in ({'tools':[]},{'max_tokens':513},{'messages':[dict(role='tool',content='x')]}):
            with self.assertRaises(ValueError):
                bridge.validate_request('/v1/chat/completions','POST',json.dumps({**base,**extra}).encode())
        with self.assertRaises(ValueError): bridge.validate_request('/connectors','GET',b'')
        self.assertEqual(bridge.validate_request('/v1/chat/completions','POST',json.dumps(base).encode()),base)

    def test_pinned_install_refuses_wrong_revision(self):
        dist = Mock(version='test'); dist.read_text.return_value='{"vcs_info":{"commit_id":"other"}}'
        with patch.object(bridge.importlib.metadata,'distribution',return_value=dist),self.assertRaises(ValueError):
            bridge.pinned_install()

    def test_tony_uses_openai_stream_protocol_for_optional_backend(self):
        brain = Brain('openjarvis',examples=False)
        response = Mock(); response.__enter__ = Mock(return_value=iter([b'data: {"choices":[{"delta":{"content":"Hola"}}]}\n',b'data: [DONE]\n']))
        response.__exit__ = Mock(return_value=False)
        with patch.object(brain,'_request',return_value=response):
            self.assertEqual(''.join(brain.stream('Hola')),'Hola')
        self.assertEqual(brain.url,'http://127.0.0.1:8766')


if __name__ == '__main__': unittest.main()
