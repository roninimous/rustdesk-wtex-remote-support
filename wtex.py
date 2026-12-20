"""Apply WTEX changes in an isolated Actions checkout. No server data is required."""
from pathlib import Path

def patch(name, old, new):
    path = Path(name)
    source = path.read_text(encoding="utf8")
    if source.count(old) != 1:
        raise RuntimeError(f"Review changed upstream source in {name}")
    path.write_text(source.replace(old, new), encoding="utf8")

cfg = "libs/hbb_common/src/config.rs"
patch(cfg, 'APP_NAME: RwLock<String> = RwLock::new("RustDesk".to_owned())',
      'APP_NAME: RwLock<String> = RwLock::new("WTEX Remote Support".to_owned())')

# Ignore cached public hosts while configuration is absent or incomplete.
for suffix, empty in [("", "String::new()"), ("s", "Vec::new()")]:
    signature = f"pub fn get_rendezvous_server{suffix}() -> " + ("Vec<String>" if suffix else "String") + " {"
    patch(cfg, signature, signature + """
        if Self::get_option("custom-rendezvous-server").trim().is_empty()
            || Self::get_option("relay-server").trim().is_empty()
            || Self::get_option("key").trim().is_empty() {
            return """ + empty + """;
        }""")

patch("src/rendezvous_mediator.rs", "pub async fn start_all() {",
      """pub async fn start_all() {
        while Config::get_rendezvous_servers().is_empty() {
            sleep(1.).await;
        }""")

main = "flutter/lib/main.dart"
patch(main, "? const DesktopTabPage()", "? const WtexSetup()")
with open(main, "a", encoding="utf8") as f:
    f.write(r"""

class WtexSetup extends StatefulWidget {
  const WtexSetup({super.key});
  @override
  State<WtexSetup> createState() => _WtexSetupState();
}

class _WtexSetupState extends State<WtexSetup> {
  static const options = ['custom-rendezvous-server', 'relay-server', 'key'];
  final fields = List.generate(3, (_) => TextEditingController());
  bool loading = true, ready = false, saving = false;
  String error = '';

  @override
  void initState() {
    super.initState();
    loadSettings();
  }

  @override
  void dispose() {
    for (final c in fields) {
      c.dispose();
    }
    super.dispose();
  }

  Future<List<String>> readSettings() async {
    final values = <String>[];
    for (final option in options) {
      values.add((await bind.mainGetOption(key: option)).trim());
    }
    return values;
  }

  bool validKey(String key) {
    try {
      return key.length == 44 && base64Decode(key).length == 32;
    } catch (_) {
      return false;
    }
  }

  Future<void> loadSettings() async {
    try {
      final values = await readSettings();
      if (!mounted) return;
      for (int i = 0; i < 3; i++) {
        fields[i].text = values[i];
      }
      ready = values.every((v) => v.isNotEmpty) && validKey(values[2]);
    } catch (_) {
      error = 'Could not read local settings. Restart the app and try again.';
    } finally {
      if (mounted) setState(() => loading = false);
    }
  }

  Future<void> save() async {
    if (saving) return;
    final values = fields.map((c) => c.text.trim()).toList();
    setState(() { saving = true; error = ''; });
    try {
      if (!validKey(values[2])) {
        error = 'Paste the 32-byte public key from id_ed25519.pub in Base64.';
        return;
      }
      for (final i in [0, 1]) {
        final host = values[i];
        if (host.isEmpty || host.contains(RegExp(r'[\s/@?#]')) ||
            (await bind.mainTestIfValidServer(server: host, testWithProxy: true)).isNotEmpty) {
          error = i == 0 ? 'Check the ID server address.' : 'Check the relay server address.';
          return;
        }
      }
      // Store the ID last, after both the key and relay are present.
      for (final i in [2, 1, 0]) {
        await bind.mainSetOption(key: options[i], value: values[i]);
      }
      final saved = await readSettings();
      ready = [0, 1, 2].every((i) => saved[i] == values[i]);
      if (!ready) error = 'Could not verify the saved settings. Please retry.';
    } catch (_) {
      error = 'Could not configure this device. Check the addresses and retry.';
    } finally {
      if (mounted) setState(() => saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    if (ready) return const DesktopTabPage();
    if (loading) return const Scaffold(body: Center(child: CircularProgressIndicator()));
    return Scaffold(body: Center(child: SingleChildScrollView(
      padding: const EdgeInsets.all(24),
      child: SizedBox(width: 480, child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          const Text('WTEX Remote Support', style: TextStyle(fontWeight: FontWeight.bold, fontSize: 24)),
          const SizedBox(height: 8),
          const Text('Set up this device. Enter a hostname or IP address with an optional port. Settings are saved locally.'),
          for (int i = 0; i < 3; i++) Padding(
            padding: const EdgeInsets.only(top: 16),
            child: TextField(controller: fields[i], enabled: !saving, autocorrect: false,
              decoration: InputDecoration(border: const OutlineInputBorder(),
                labelText: ['ID server', 'Relay server', 'Server public key'][i]))),
          const SizedBox(height: 10),
          const Text('Use id_ed25519.pub only. Never paste a private key or password.'),
          if (error.isNotEmpty) Text(error, style: TextStyle(color: Theme.of(context).colorScheme.error)),
          const SizedBox(height: 16),
          ElevatedButton(onPressed: saving ? null : save, child: Text(saving ? 'Saving…' : 'Save and continue')),
          TextButton(onPressed: saving ? null : () => windowManager.close(), child: const Text('Close')),
        ],
      )),
    )));
  }
}
""")
