"""Apply WTEX branding and network defaults to a fresh RustDesk checkout."""
import base64, os, re
from pathlib import Path

def address(name):
    value = os.environ.get(name, '').strip()
    match = re.fullmatch(r'([a-zA-Z0-9][a-zA-Z0-9.-]*|\[[0-9A-Fa-f:]+\])(?::([0-9]+))?', value)
    if not match or not 1 <= int(match[2] or 1) <= 65535:
        raise SystemExit(f'Set {name} to a host with optional port, without a URL scheme')
    return value

key = os.environ.get('WTEX_KEY', '').strip()
if len(base64.b64decode(key, validate=True)) != 32:
    raise SystemExit('WTEX_KEY must be the base64 public key from id_ed25519.pub')
options = {'custom-rendezvous-server': address('WTEX_ID'),
           'relay-server': address('WTEX_RELAY'), 'key': key}
path = Path('libs/hbb_common/src/config.rs')
source = path.read_text(encoding='utf8')
entries = ', '.join(f'("{k}".to_owned(), "{v}".to_owned())' for k,v in options.items())
for old,new in [
    ('APP_NAME: RwLock<String> = RwLock::new("RustDesk".to_owned())',
     'APP_NAME: RwLock<String> = RwLock::new("WTEX Remote Support".to_owned())'),
    ('DEFAULT_SETTINGS: RwLock<HashMap<String, String>> = Default::default()',
     'DEFAULT_SETTINGS: RwLock<HashMap<String, String>> = RwLock::new(HashMap::from(['+entries+']))')]:
    if source.count(old) != 1:
        raise SystemExit('Unexpected RustDesk source version. Review wtex.py before proceeding.')
    source = source.replace(old,new)
path.write_text(source, encoding='utf8')
