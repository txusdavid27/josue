"""Encrypted, authenticated snapshots with SQLite backup and restore verification.

Keys are private files outside the repository and never included in snapshots.
OpenSSL AES-256-CBC/PBKDF2 plus encrypt-then-HMAC-SHA256; verify before decrypt.
"""
import argparse
import base64
import hashlib
import hmac
import json
import os
from pathlib import Path, PurePosixPath
import sqlite3
import subprocess
import tarfile
import tempfile
import uuid
from contextlib import closing


def digest(path):
    value = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda:stream.read(1024**2),b''):
            value.update(block)
    return value.hexdigest()


def authentication(path,key):
    mac = hmac.new(hashlib.sha256(b'josue-backup-auth-v1\0'+key).digest(),digestmod='sha256')
    with path.open('rb') as stream:
        for block in iter(lambda:stream.read(1024**2),b''):
            mac.update(block)
    return mac.hexdigest()


def openssl(source,destination,key,decrypt=False):
    argv = ['/usr/bin/openssl','enc','-aes-256-cbc','-pbkdf2','-iter','200000','-md','sha256',
            '-pass','file:'+str(key),'-in',str(source),'-out',str(destination)]
    if decrypt:
        argv.append('-d')
    subprocess.run(argv,check=True,capture_output=True,timeout=300)


def selected(root):
    for directory,dirs,files in os.walk(root,followlinks=False):
        parent = Path(directory)
        dirs[:] = sorted(d for d in dirs if d not in ('.git','local_models','__pycache__','.pytest_cache')
                         and not d.startswith('.venv') and not (parent/d).is_symlink())
        for name in sorted(files):
            path = parent/name
            if path.is_symlink() or not path.is_file() or name == '.DS_Store' or name.endswith(('.pyc','.pyo')):
                continue
            # Never package common credential files, even inside the project.
            if name == '.env' or name.endswith(('.env','.key','.pem')):
                continue
            yield path


def create(root,store,keys,memory=None):
    root = Path(root).resolve(strict=True)
    store = Path(store).expanduser().resolve()
    keys = Path(keys).expanduser().resolve()
    if store.is_relative_to(root) or keys.is_relative_to(root) or keys.is_relative_to(store):
        raise ValueError('Backup store and key directory must be outside project; keys separate from store')
    identifier = 'josue-'+uuid.uuid4().hex
    store.mkdir(parents=True,exist_ok=True,mode=0o700)
    keys.mkdir(parents=True,exist_ok=True,mode=0o700)
    folder = store/identifier
    folder.mkdir(mode=0o700)
    key_path = keys/(identifier+'.key')
    with key_path.open('xb') as stream:
        os.chmod(key_path,0o600)
        stream.write(base64.b64encode(os.urandom(32))+b'\n')
    ciphertext = folder/'snapshot.enc'
    with tempfile.TemporaryDirectory(dir=folder,prefix='private-staging-') as temporary:
        staging = Path(temporary)
        manifest = dict(schema_version=1,id=identifier,files={},excluded=['.git','local_models','.venv*','caches','credential files'],
                        source_head=subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip())
        bundle = staging/'history.bundle'
        subprocess.run(['git','bundle','create',str(bundle),'--all'],cwd=root,check=True,capture_output=True)
        archive = staging/'snapshot.tar.gz'
        with tarfile.open(archive,'w:gz',compresslevel=3) as tar:
            for source in selected(root):
                relative = 'project/'+source.relative_to(root).as_posix()
                copied = staging/'copy'
                # Snapshot each file and record exactly the bytes archived.
                import shutil
                shutil.copyfile(source,copied)
                manifest['files'][relative] = dict(bytes=copied.stat().st_size,sha256=digest(copied))
                tar.add(copied,arcname=relative,recursive=False)
            manifest['files']['history.bundle'] = dict(bytes=bundle.stat().st_size,sha256=digest(bundle))
            tar.add(bundle,arcname='history.bundle')
            if memory and Path(memory).expanduser().is_file():
                db = staging/'memory.sqlite3'
                # SQLite backup includes a consistent view of committed WAL data.
                with closing(sqlite3.connect(Path(memory).expanduser().as_uri()+'?mode=ro',uri=True)) as source:
                    with closing(sqlite3.connect(db)) as target:
                        source.backup(target)
                manifest['files']['memory/memory.sqlite3'] = dict(bytes=db.stat().st_size,sha256=digest(db))
                tar.add(db,arcname='memory/memory.sqlite3')
            metadata = staging/'manifest.json'
            metadata.write_text(json.dumps(manifest,sort_keys=True,indent=2)+'\n')
            tar.add(metadata,arcname='manifest.json')
        openssl(archive,ciphertext,key_path)
    metadata = dict(schema_version=1,id=identifier,ciphertext='snapshot.enc',ciphertext_sha256=digest(ciphertext),
                    bytes=ciphertext.stat().st_size,algorithm='AES-256-CBC/PBKDF2-SHA256-200000 + HMAC-SHA256',
                    hmac_sha256=authentication(ciphertext,key_path.read_bytes().strip()),
                    key_fingerprint=hashlib.sha256(key_path.read_bytes().strip()).hexdigest()[:16],
                    files=len(manifest['files']),source_head=manifest['source_head'])
    (folder/'backup.json').write_text(json.dumps(metadata,sort_keys=True,indent=2)+'\n')
    receipt = verify(folder,key_path)
    (folder/'restore-check.json').write_text(json.dumps(receipt,sort_keys=True,indent=2)+'\n')
    return dict(folder=str(folder),key_file=str(key_path),**receipt)


def verify(folder,key_path,destination=None):
    folder = Path(folder).expanduser().resolve(strict=True)
    key_path = Path(key_path).expanduser().resolve(strict=True)
    if destination is not None:
        destination = Path(destination).expanduser().absolute()
        if destination.exists() or destination.is_symlink():
            raise ValueError('Restore destination already exists; refusing overwrite')
        destination.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    metadata = json.loads((folder/'backup.json').read_text())
    encrypted = folder/'snapshot.enc'
    if digest(encrypted) != metadata['ciphertext_sha256'] or not hmac.compare_digest(
            authentication(encrypted,key_path.read_bytes().strip()),metadata['hmac_sha256']):
        raise ValueError('Ciphertext integrity/authentication failed; refusing decryption')
    with tempfile.TemporaryDirectory(prefix='josue-restore-check-',dir=destination.parent if destination else None) as directory:
        root = Path(directory)
        archive = root/'snapshot.tar.gz'
        openssl(encrypted,archive,key_path,decrypt=True)
        target = root/'restored'; target.mkdir(mode=0o700)
        with tarfile.open(archive) as tar:
            members = tar.getmembers()
            names = [m.name for m in members]
            if len(set(names)) != len(names):
                raise ValueError('Duplicate archive paths')
            for member in members:
                name = PurePosixPath(member.name)
                if name.is_absolute() or '..' in name.parts or not member.isfile():
                    raise ValueError('Unsafe archive member')
            manifest = json.load(tar.extractfile('manifest.json'))
            if set(names) != set(manifest['files'])|{'manifest.json'}:
                raise ValueError('Unexpected archive members')
            tar.extractall(target,filter='data')
        for name,record in manifest['files'].items():
            file = target/name
            if file.stat().st_size != record['bytes'] or digest(file) != record['sha256']:
                raise ValueError('Restored file differs: '+name)
        db = target/'memory/memory.sqlite3'
        if db.exists():
            with closing(sqlite3.connect(db)) as connection:
                if connection.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                    raise ValueError('Restored SQLite integrity failed')
        scratch = root/'git-verify'
        subprocess.run(['git','init','--bare',str(scratch)],check=True,capture_output=True)
        subprocess.run(['git','-C',str(scratch),'bundle','verify',str(target/'history.bundle')],check=True,capture_output=True)
        if destination is not None:
            if destination.exists():
                raise ValueError('Restore destination appeared concurrently')
            target.rename(destination)
    return dict(status='verified',restored_files=len(manifest['files']),ciphertext_sha256=metadata['ciphertext_sha256'],
                sqlite_verified='memory/memory.sqlite3' in manifest['files'],
                **({'restored_to':str(destination)} if destination else {}))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=('create','verify','restore'))
    parser.add_argument('--root',type=Path,default=Path.cwd())
    parser.add_argument('--folder',type=Path)
    parser.add_argument('--key',type=Path)
    parser.add_argument('--destination',type=Path)
    args = parser.parse_args(argv)
    if args.action == 'create':
        result = create(args.root,Path.home()/'.josue/backups',Path.home()/'.josue/backup-keys',Path.home()/'.josue/memory.sqlite3')
    else:
        if args.folder is None or args.key is None:
            parser.error('verify requires --folder and --key')
        if args.action == 'restore' and args.destination is None:
            parser.error('restore requires --destination (new directory)')
        result = verify(args.folder,args.key,args.destination if args.action == 'restore' else None)
    print(json.dumps(result,indent=2))


if __name__ == '__main__':
    main()
